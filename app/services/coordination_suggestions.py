"""Deterministic, template-based coordination suggestions (phase 3).

Suggestions are bounded *draft* actions generated from rule templates over the
merged relations / issues / dependency graph. They:

* never contain approval or guarantee language (enforced by the schema);
* always require human confirmation;
* carry a stable ``suggestion_id`` (identical inputs -> identical ids);
* mark ``generation_source`` as ``rule_template`` for pure-rule findings and
  ``hybrid`` when the related relation involved the semantic layer;
* are deduplicated and deterministically ordered.

``no_relation`` findings never produce a suggestion.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from app.schemas.requirement_relations import (
    DependencyGraph,
    JudgmentSource,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)
from app.schemas.semantic_conflict import (
    CoordinationSuggestion,
    CoordinationSuggestionType,
    SemanticConflictDecision,
    SemanticRelationType,
)

#: Relation type -> (suggestion type, action template).
_RELATION_TEMPLATES: dict[RelationType, tuple[CoordinationSuggestionType, str]] = {
    RelationType.RESPONSIBILITY_CONFLICT: (
        CoordinationSuggestionType.CLARIFY_RESPONSIBILITY,
        "两部门对同一事项的职责边界存在重叠或歧义，请召集相关部门明确牵头方与配合方职责分工。",
    ),
    RelationType.TEMPORAL_CONFLICT: (
        CoordinationSuggestionType.ADJUST_TIME_WINDOW,
        "两条需求的作业时间窗口存在重叠，请协调错峰调整时间窗口后重新确认。",
    ),
    RelationType.SPATIAL_CONFLICT: (
        CoordinationSuggestionType.ADJUST_SPATIAL_SCOPE,
        "两条需求的空间范围存在冲突，请协调调整作业空域范围或划分时段使用。",
    ),
    RelationType.RESOURCE_CONFLICT: (
        CoordinationSuggestionType.CLARIFY_RESOURCE_ALLOCATION,
        "两条需求对同一资源存在竞争，请明确资源分配方案或共享使用规则。",
    ),
    RelationType.DEPENDENCY: (
        CoordinationSuggestionType.ADD_PREREQUISITES,
        "两条需求之间存在先后依赖，请在被依赖需求中补充前置条件并同步排期。",
    ),
    RelationType.DUPLICATE: (
        CoordinationSuggestionType.ORGANIZE_CROSS_DEPARTMENT_REVIEW,
        "两条需求疑似重复建设，请组织跨部门评审确认是否合并立项。",
    ),
    RelationType.OBJECTIVE_CONFLICT: (
        CoordinationSuggestionType.ORGANIZE_CROSS_DEPARTMENT_REVIEW,
        "两条需求的目标方向可能相互抵触，请组织跨部门评审对齐目标后再推进。",
    ),
    RelationType.POLICY_CONFLICT: (
        CoordinationSuggestionType.REQUEST_PROFESSIONAL_APPROVAL,
        "该事项涉及政策符合性疑点，请提请具备审批权限的主管部门作人工审批评估，本系统不出具批准结论。",
    ),
}

_CYCLE_ACTION = "需求依赖关系存在循环（{cycle}），请组织跨部门评审打破循环依赖并确定实施顺序。"
_GAP_ACTION = "需求 {requirement_id} 缺少关键信息（{fields}），请补充后重新提交分析。"
_INSUFFICIENT_ACTION = (
    "语义分析因信息或证据不足未能给出结论（{left}/{right}），请补充相关材料或政策依据后复核。"
)


def suggestion_id_for(
    *, suggestion_type: CoordinationSuggestionType, related_ids: list[str]
) -> str:
    payload = json.dumps(
        {"type": suggestion_type.value, "related": sorted(related_ids)},
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"sug-{digest}"


def generate_coordination_suggestions(
    *,
    relations: list[RequirementRelation],
    issues: list[RequirementIssue],
    dependency_graph: DependencyGraph | None = None,
    semantic_decisions: list[SemanticConflictDecision] | None = None,
) -> list[CoordinationSuggestion]:
    """Generate bounded draft suggestions from templates. Never approves."""

    suggestions: dict[str, CoordinationSuggestion] = {}

    for relation in sorted(relations, key=lambda r: r.relation_id):
        template = _RELATION_TEMPLATES.get(relation.relation_type)
        if template is None:
            continue
        suggestion_type, action = template
        source: Literal["rule_template", "hybrid"] = (
            "hybrid"
            if relation.judgment_source in (JudgmentSource.LLM, JudgmentSource.RULE_AND_LLM)
            else "rule_template"
        )
        _add(
            suggestions,
            suggestion_type=suggestion_type,
            action=action,
            related_ids=[relation.relation_id],
            parties=sorted(set(relation.requirement_ids)),
            source=source,
        )

    for issue in sorted(issues, key=lambda i: i.issue_id):
        if issue.relation_type is not RelationType.INFORMATION_GAP:
            continue
        _add(
            suggestions,
            suggestion_type=CoordinationSuggestionType.SUPPLEMENT_INFORMATION,
            action=_GAP_ACTION.format(
                requirement_id=issue.requirement_id,
                fields="、".join(sorted(issue.affected_fields)) or "关键字段",
            ),
            related_ids=[issue.issue_id],
            parties=[issue.requirement_id],
            source="rule_template",
        )

    if dependency_graph is not None:
        for cycle in dependency_graph.cycles:
            _add(
                suggestions,
                suggestion_type=CoordinationSuggestionType.ORGANIZE_CROSS_DEPARTMENT_REVIEW,
                action=_CYCLE_ACTION.format(cycle=" -> ".join(cycle)),
                related_ids=[f"cycle:{'|'.join(sorted(cycle))}"],
                parties=sorted(set(cycle)),
                source="rule_template",
            )

    for decision in sorted(
        semantic_decisions or [],
        key=lambda d: (d.left_requirement_id, d.right_requirement_id),
    ):
        if decision.relation_type is SemanticRelationType.NO_RELATION:
            continue  # no relation -> no suggestion, ever
        if decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION:
            _add(
                suggestions,
                suggestion_type=CoordinationSuggestionType.SUPPLEMENT_INFORMATION,
                action=_INSUFFICIENT_ACTION.format(
                    left=decision.left_requirement_id,
                    right=decision.right_requirement_id,
                ),
                related_ids=[
                    f"pair:{decision.left_requirement_id}|{decision.right_requirement_id}"
                ],
                parties=sorted({decision.left_requirement_id, decision.right_requirement_id}),
                source="hybrid",
            )

    return sorted(
        suggestions.values(),
        key=lambda s: (s.suggestion_type.value, s.suggestion_id or ""),
    )


def _add(
    suggestions: dict[str, CoordinationSuggestion],
    *,
    suggestion_type: CoordinationSuggestionType,
    action: str,
    related_ids: list[str],
    parties: list[str],
    source: Literal["rule_template", "llm", "hybrid"],
) -> None:
    sid = suggestion_id_for(suggestion_type=suggestion_type, related_ids=related_ids)
    if sid in suggestions:
        return
    suggestions[sid] = CoordinationSuggestion(
        suggestion_id=sid,
        suggestion_type=suggestion_type,
        related_relation_ids=sorted(related_ids),
        suggested_action=action,
        responsible_parties=parties,
        evidence_refs=[],
        requires_human_confirmation=True,
        generation_source=source,
    )
