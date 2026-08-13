"""Deterministic rendering of a completed pipeline analysis into a natural-language
Agent answer (Phase F2.8 — Agent Final Response Generation).

The pipeline already computes the structured conflict analysis; this layer only
*explains* it for a human user. It never re-runs the analysis, never guesses
evidence, and never leaks internal metadata (raw status enums, tool-call counts)
as the main content — those stay in the execution events.

Inputs: the agent action and the pipeline response (whose ``analysis`` carries
the hybrid conflict result plus the extracted requirement sessions).

Output: a plain-text, multi-line Chinese answer. The frontend renders agent
answers with ``white-space: pre-wrap``, so newlines and simple ``·`` bullets are
safe; there is no markdown rendering.

The generator reads requirement *titles* from the pipeline sessions and swaps the
draft UUIDs that rules embed inside ``explanation`` strings for human labels
(``任务一「物流配送」``), so no raw UUID ever reaches the user.
"""

from __future__ import annotations

import re

from app.schemas.hybrid_api import HybridConflictAnalysisResponse
from app.schemas.pipeline import RequirementPipelineResponse
from app.services.operational_consistency import compare_snapshot_dimensions

#: Deterministic-relation type value -> human label.
_RELATION_LABELS: dict[str, str] = {
    "duplicate": "重复/相似任务",
    "spatial_conflict": "空间（空域）范围冲突",
    "temporal_conflict": "时间安排冲突",
    "resource_conflict": "资源占用冲突",
    "responsibility_conflict": "责任归属冲突",
    "policy_conflict": "政策规定冲突",
    "dependency": "任务依赖关系",
    "information_gap": "信息缺口",
    "objective_conflict": "目标冲突",
}

#: Relation severity value -> short marker prepended to a relation line.
_SEVERITY_MARKERS: dict[str, str] = {
    "critical": "【严重】",
    "high": "【高】",
    "medium": "【中】",
    "low": "【低】",
}

#: Chinese ordinals for labeling requirements 1..5 (schema caps at 5).
_ORDINALS: tuple[str, ...] = ("一", "二", "三", "四", "五")

#: Safety cap so the answer always fits ``AgentChatTurnResponse.answer`` (8000).
_ANSWER_MAX_CHARS = 7900
_UUID_PATTERN = re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b")


class AnalysisResponseGenerator:
    """Compose a professional, follow-up-friendly Chinese answer from a completed
    pipeline run. Stateless and deterministic — trivially testable offline."""

    def generate(self, action: str, pipeline: RequirementPipelineResponse) -> str:
        analysis = pipeline.analysis
        labels = _build_labels(pipeline)
        paragraphs: list[str] = [_conclusion(action, analysis)]

        dimension = compare_snapshot_dimensions(
            {
                "normalized_requirements": list(analysis.normalized_requirements),
                "merged_relations": list(analysis.merged_relations),
            }
        )
        recognized = _recognized_tasks_sentence(pipeline)
        if recognized:
            paragraphs.append(recognized)
        paragraphs.append(_dimension_sentence(dimension))

        concrete = [
            relation
            for relation in analysis.merged_relations
            if relation.get("relation_type") != "information_gap"
        ]
        if concrete:
            relation_text = _relation_line(concrete[0], labels).removeprefix("· ")
            relation_text = re.sub(r"^【[^】]+】", "", relation_text)
            paragraphs.append(f"当前需要重点关注{relation_text}")

        if analysis.issues:
            issue = analysis.issues[0]
            issue_text = _sanitize_display_text(
                str(issue.get("explanation", "") or "信息不完整，需要补充。"), labels
            ).rstrip("。")
            paragraphs.append(
                f"{issue_text}。这会影响{_issue_impact(issue)}，因此目前不宜作出确定性判断。"
            )

        paragraphs.append(_policy_sentence(analysis))

        if analysis.coordination_suggestions:
            suggestion = analysis.coordination_suggestions[0]
            action_text = _sanitize_display_text(suggestion.suggested_action, labels).rstrip("。")
            if not _is_stale_information_gap_suggestion(analysis, action_text):
                suggestion_sentence = f"下一步建议先{action_text}。"
                if suggestion.responsible_parties:
                    responsible = "、".join(suggestion.responsible_parties)
                    suggestion_sentence += f"建议由{responsible}牵头。"
                paragraphs.append(suggestion_sentence)

        paragraphs.append(_follow_up(analysis))
        answer = "\n\n".join(
            _sanitize_display_text(paragraph, labels)
            for paragraph in paragraphs
            if paragraph.strip()
        ).strip()
        if len(answer) > _ANSWER_MAX_CHARS:
            answer = answer[:_ANSWER_MAX_CHARS].rstrip() + "…"
        return answer


def _is_stale_information_gap_suggestion(
    analysis: HybridConflictAnalysisResponse, suggestion: str
) -> bool:
    """Reject advisory text that resurrects a cleared information gap.

    Semantic suggestions are advisory output. They must never resurrect an
    information gap after the deterministic, persisted result is completed and
    contains neither relations nor issues.
    """

    return (
        analysis.final_status.value == "completed"
        and not analysis.merged_relations
        and not analysis.issues
        and bool(
            re.search(
                r"(?:信息|证据).{0,4}不足|缺少.{0,8}信息|补充.{0,12}(?:信息|材料|依据)|待确认|待核验",
                suggestion,
            )
        )
    )


# --------------------------------------------------------------------------- #
# Requirement labels
# --------------------------------------------------------------------------- #


def _build_labels(pipeline: RequirementPipelineResponse) -> dict[str, str]:
    """Map draft-id -> human label, falling back to ``任务一/二/…`` by position.

    The analysis relations reference requirement ids that are the pipeline's
    ``draft_ids`` (extracted-draft UUIDs). The sessions carry the human-readable
    titles, so the label becomes ``任务一「物流配送」`` when a title exists.
    """
    labels: dict[str, str] = {}
    for index in range(min(len(pipeline.requirements), len(_ORDINALS))):
        label = _display_name(index, pipeline) or f"任务{_ORDINALS[index]}"
        draft_id = pipeline.draft_ids[index] if index < len(pipeline.draft_ids) else None
        if draft_id:
            labels[draft_id] = label
    # Last-resort fallback so every analysed id still gets a readable label even
    # when the pipeline carried no sessions/draft_ids (e.g. in tests).
    for index, requirement_id in enumerate(pipeline.analysis.requirement_ids):
        if requirement_id in labels:
            continue
        if index < len(_ORDINALS):
            labels[requirement_id] = f"任务{_ORDINALS[index]}"
    return labels


def _task_label(index: int, pipeline: RequirementPipelineResponse) -> str:
    ordinal = _ORDINALS[index] if index < len(_ORDINALS) else str(index + 1)
    title = _display_name(index, pipeline)
    return f"任务{ordinal}" + (f"「{title}」" if title else "")


def _display_name(index: int, pipeline: RequirementPipelineResponse) -> str:
    """Return a business name without an internal id or ordinal wrapper."""
    title = ""
    department = ""
    if index < len(pipeline.sessions):
        draft = pipeline.sessions[index].draft
        title_value = getattr(draft, "title", None)
        if title_value is not None and getattr(title_value, "value", None):
            title = str(title_value.value).strip()
        department_value = getattr(draft, "department_alias", None)
        if department_value is not None and getattr(department_value, "value", None):
            department = str(department_value.value).strip()
    if not title:
        return ""
    task_name = title if title.endswith("任务") else f"{title}任务"
    if not department or task_name.startswith(department):
        return task_name
    department_stem = department.removesuffix("部门")
    if department_stem and task_name.startswith(department_stem):
        return f"{department}{task_name.removeprefix(department_stem)}"
    return f"{department}{task_name}"


def _recognized_tasks_sentence(pipeline: RequirementPipelineResponse) -> str:
    labels = [
        _task_label(index, pipeline)
        for index in range(min(len(pipeline.requirements), len(_ORDINALS)))
    ]
    if not labels:
        return ""
    return f"已识别的任务包括：{'、'.join(labels)}。"


def _label_for(requirement_id: str, labels: dict[str, str]) -> str:
    return labels.get(requirement_id, "另一任务")


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #


def _conclusion(action: str, analysis: HybridConflictAnalysisResponse) -> str:
    relations = analysis.merged_relations
    pending = len(analysis.issues)
    concrete = [r for r in relations if r.get("relation_type") != "information_gap"]
    status = analysis.final_status.value

    lead = "已按你的调整重新分析。" if action == "reanalyze" else "分析完成。"

    if status == "completed":
        if concrete:
            gap_tail = f"，另有 {pending} 项待确认事项" if pending else ""
            return (
                f"{lead}已对 {analysis.requirement_count} 项任务完成结构化冲突分析，"
                f"共检出 {len(concrete)} 项冲突/关系{gap_tail}。具体如下："
            )
        if pending:
            return (
                f"{lead}已对 {analysis.requirement_count} 项任务完成结构化抽取与冲突分析，"
                f"未检出明确冲突，但有 {pending} 项待确认事项需要补充。"
            )
        return (
            f"{lead}已对 {analysis.requirement_count} 项任务完成结构化抽取与冲突分析，"
            "未检出明确冲突关系，也暂无需人工确认的信息缺口。"
        )
    if status == "needs_more_information":
        return (
            f"{lead}当前信息不足以形成确定性结论，已识别 {pending} 项信息缺口/待确认事项，"
            "需补充后才能判定任务间关系。"
        )
    if status in {"waiting_for_human", "manual_intervention_required"}:
        return f"{lead}分析已完成，但存在需要人工复核的环节，请在下方核对标注项后再处理。"
    if status == "failed":
        return f"{lead}本次分析未能完成（{analysis.error_code or '未知错误'}）。"
    return f"{lead}已对 {analysis.requirement_count} 项任务完成结构化分析。"


def _overview_section(pipeline: RequirementPipelineResponse) -> list[str]:
    lines: list[str] = []
    for index in range(min(len(pipeline.requirements), len(_ORDINALS))):
        lines.append(f"{_task_label(index, pipeline)}：{_brief(pipeline.requirements[index])}")
    if not lines:
        return []
    return ["【任务概览】", *lines]


def _relations_section(
    analysis: HybridConflictAnalysisResponse, labels: dict[str, str]
) -> list[str]:
    concrete = [r for r in analysis.merged_relations if r.get("relation_type") != "information_gap"]
    if not concrete:
        return []
    return ["【冲突与风险】", *[_relation_line(r, labels) for r in concrete]]


def _pending_section(analysis: HybridConflictAnalysisResponse, labels: dict[str, str]) -> list[str]:
    if not analysis.issues:
        return []
    lines = ["【待确认事项】"]
    for issue in analysis.issues:
        explanation = str(issue.get("explanation", "") or "")
        requirement_id = issue.get("requirement_id")
        if isinstance(requirement_id, str) and requirement_id:
            explanation = _swap_requirement_id(explanation, requirement_id, labels)
        lines.append(f"· {explanation or '信息不完整，需补充。'}")
    return lines


def _policy_section(analysis: HybridConflictAnalysisResponse) -> list[str]:
    review = analysis.evidence_review
    if review is None:
        return []
    lines = ["【政策依据】"]
    policy_review = review.policy_evidence_review
    if policy_review is not None:
        applicable = policy_review.applicable_count
        uncertain = policy_review.uncertain_count
        rejected = policy_review.rejected_count
        if policy_review.approved:
            base = f"· 已对 {applicable} 条政策证据完成核验并确认适用"
            tail = f"，另有 {uncertain} 条存在不确定性。" if uncertain else "。"
            lines.append(base + tail)
        else:
            lines.append(
                f"· 政策证据核验未完全通过：适用 {applicable} 条、不确定 {uncertain} 条、"
                f"不可用 {rejected} 条。"
            )
        if policy_review.requires_human_review:
            lines.append("· 部分政策证据需人工复核后再作为依据。")
    elif review.passed:
        lines.append("· 相关冲突判断的政策证据已完成审查，未发现证据失效或不适用情形。")
    return lines


def _policy_sentence(analysis: HybridConflictAnalysisResponse) -> str:
    """State only the existing evidence-review result, without a report section."""

    review = analysis.evidence_review
    if review is None:
        return "本次未形成可直接政策依据，因此不会将任何政策结论作为确定性依据。"
    policy_review = review.policy_evidence_review
    if policy_review is None:
        return "本次未形成可直接政策依据，因此相关判断仍需结合后续材料或人工复核。"
    if policy_review.approved:
        tail = (
            f"，另有 {policy_review.uncertain_count} 条仍存在不确定性"
            if policy_review.uncertain_count
            else ""
        )
        return f"已对 {policy_review.applicable_count} 条政策证据完成核验并确认适用{tail}。"
    return (
        "当前未形成可直接作为确定性结论的政策依据；"
        f"已核验的证据中有 {policy_review.uncertain_count} 条不确定、"
        f"{policy_review.rejected_count} 条不可用。"
    )


def _dimension_sentence(comparison: object) -> str:
    """Render overlaps without reclassifying them as composite relations."""
    time_overlap = getattr(comparison, "time_overlap", None)
    altitude_overlap = getattr(comparison, "altitude_overlap", None)
    spatial_overlap = getattr(comparison, "spatial_overlap", None)
    parts: list[str] = []
    if time_overlap is True:
        overlap = getattr(comparison, "time_overlap_range", None)
        parts.append(f"时间窗口仍有重叠{f'（{overlap}）' if overlap else ''}")
    elif time_overlap is False:
        parts.append("时间窗口无重叠")
    if altitude_overlap is True:
        overlap = getattr(comparison, "altitude_overlap_range", None)
        parts.append(f"高度区间有重叠{f'（{overlap}）' if overlap else ''}")
    elif altitude_overlap is False:
        parts.append("高度区间已分离")
    if spatial_overlap is True:
        parts.append("两项任务仍位于同一作业区域")
    elif spatial_overlap is False:
        parts.append("作业区域无重叠")
    if not parts:
        return "当前结构化数据不足以完成时间、高度、空间的逐维比较。"
    relation_count = getattr(comparison, "composite_relation_count", 0)
    composite = "已形成" if getattr(comparison, "composite_conflict", False) else "未形成"
    return (
        "逐维比较：" + "；".join(parts) + "。"
        f"按照当前冲突规则，综合运行冲突{composite}"
        f"（engine relation {relation_count} 项）。"
    )


def _issue_impact(issue: dict[str, object]) -> str:
    fields = issue.get("affected_fields")
    if not isinstance(fields, list):
        return "任务间关系和适用条件的判断"
    impacts = {
        "spatial_scope": "空间范围是否重叠的判断",
        "time_window": "时间窗口是否冲突的判断",
        "resource_claims": "资源是否存在竞争的判断",
        "responsible_parties": "职责边界的判断",
        "policy_constraints": "政策约束是否适用的判断",
    }
    described = [impacts[field] for field in fields if isinstance(field, str) and field in impacts]
    return "、".join(described) if described else "任务间关系和适用条件的判断"


def _suggestions_section(analysis: HybridConflictAnalysisResponse) -> list[str]:
    suggestions = analysis.coordination_suggestions
    if not suggestions:
        return []
    lines = ["【建议下一步】"]
    for suggestion in suggestions[:5]:
        action_text = suggestion.suggested_action
        if suggestion.responsible_parties:
            action_text += f"（建议由 {'、'.join(suggestion.responsible_parties)} 牵头）"
        lines.append(f"· {action_text}")
    return lines


def _follow_up(analysis: HybridConflictAnalysisResponse) -> str:
    if analysis.issues:
        return "你可以补充上述缺失信息后让我重新分析，或追问某一冲突对应的具体政策依据。"
    if analysis.merged_relations:
        return "你可以追问某一冲突对应的政策依据、调整任务条件重新分析，或补充新的任务信息。"
    return "你可以继续补充任务条件、追问政策依据，或调整参数后让我重新分析。"


# --------------------------------------------------------------------------- #
# Line helpers
# --------------------------------------------------------------------------- #


def _relation_line(relation: dict[str, object], labels: dict[str, str]) -> str:
    relation_type = str(relation.get("relation_type", ""))
    type_label = _RELATION_LABELS.get(relation_type, relation_type or "关系")
    severity = _SEVERITY_MARKERS.get(str(relation.get("severity", "")), "")
    explanation = str(relation.get("explanation", "") or "")
    requirement_ids = relation.get("requirement_ids")
    if isinstance(requirement_ids, list):
        for requirement_id in requirement_ids:
            if not isinstance(requirement_id, str):
                continue
            explanation = _swap_requirement_id(explanation, requirement_id, labels)
        pair_labels = [_label_for(rid, labels) for rid in requirement_ids if isinstance(rid, str)]
        if len(pair_labels) == 2 and not all(label in explanation for label in pair_labels):
            explanation = f"{pair_labels[0]} 与 {pair_labels[1]}：{explanation}"
    review_flag = "（需人工复核）" if relation.get("requires_human_review") else ""
    return f"· {severity}{type_label}{review_flag}：{explanation}"


def _swap_requirement_id(text: str, requirement_id: str, labels: dict[str, str]) -> str:
    del requirement_id
    return _sanitize_display_text(text, labels)


def _sanitize_display_text(text: str, labels: dict[str, str]) -> str:
    """Apply source-backed task labels, then remove any residual UUID defensively."""

    for requirement_id, label in sorted(
        labels.items(), key=lambda item: len(item[0]), reverse=True
    ):
        text = text.replace(f"需求 {requirement_id}", label)
        text = text.replace(requirement_id, label)
        text = text.replace(f"需求 {label}", label)
    text = _UUID_PATTERN.sub("相关任务", text)
    text = re.sub(r"[（(]\s*operate\s*[）)]", "", text, flags=re.IGNORECASE)
    return re.sub(r"[ \t]{2,}", "", text)


def _brief(text: str) -> str:
    compact = " ".join(text.split())
    return compact[:60] + ("…" if len(compact) > 60 else "")
