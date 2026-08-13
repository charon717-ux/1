"""Deterministic gate deciding which requirement pairs may enter the LLM.

The gate is explainable and stable: every decision carries a reason code.
It only admits pairs that the deterministic engine cannot reliably classify,
and it blocks pairs that need external data, are already covered by a
high-confidence deterministic conflict, or ask the model to approve.
"""

from __future__ import annotations

from itertools import combinations

from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import (
    DeferredCheck,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)
from app.schemas.semantic_conflict import (
    GateDecision,
    GateReasonCode,
    RequirementPair,
    SemanticGateResult,
)

# Relation types considered "conflicts" for gate blocking.
_CONFLICT_TYPES = frozenset(
    {
        RelationType.SPATIAL_CONFLICT,
        RelationType.TEMPORAL_CONFLICT,
        RelationType.RESOURCE_CONFLICT,
        RelationType.RESPONSIBILITY_CONFLICT,
        RelationType.POLICY_CONFLICT,
    }
)

# Deferred checks that need external data must NOT enter the LLM.
_EXTERNAL_DATA_DEFERRED = frozenset({"RESOURCE_CAPACITY_EXCEEDED"})

_APPROVAL_HINTS = ("批准", "审批通过", "可直接运行", "合法合规")
_BLOCK_HINTS = ("禁止", "不得", "严禁", "不允许")
_ALLOW_HINTS = ("允许", "开放", "支持", "可以")
_DEPENDENCY_HINTS = (
    "依赖",
    "前置",
    "完成后",
    "完成之后",
    "后续",
    "先完成",
    "基于",
    "供后续",
    "以此为前提",
)


class SemanticAnalysisGate:
    def __init__(self, *, min_conflict_confidence_to_block: float = 0.8) -> None:
        if not 0.0 <= min_conflict_confidence_to_block <= 1.0:
            raise ValueError("min_conflict_confidence_to_block must be in [0, 1]")
        self._block_threshold = min_conflict_confidence_to_block

    def evaluate(
        self,
        requirements: list[NormalizedRequirement],
        relations: list[RequirementRelation],
        deferred: list[DeferredCheck] | None = None,
        issues: list[RequirementIssue] | None = None,
    ) -> SemanticGateResult:
        deferred = deferred or []
        relations_for: dict[tuple[str, ...], list[RequirementRelation]] = {}
        for relation in relations:
            key = tuple(sorted(relation.requirement_ids))
            relations_for.setdefault(key, []).append(relation)

        decisions: list[GateDecision] = []
        candidates: list[RequirementPair] = []
        blocked: list[RequirementPair] = []

        for left, right in combinations(requirements, 2):
            pair = RequirementPair(left_id=left.requirement_id, right_id=right.requirement_id)
            decision = self._decide(
                pair,
                left,
                right,
                relations_for.get(tuple(sorted((left.requirement_id, right.requirement_id))), []),
                deferred,
            )
            decisions.append(decision)
            if decision.should_invoke_llm:
                candidates.append(pair)
            else:
                blocked.append(pair)

        return SemanticGateResult(
            should_invoke_llm=bool(candidates),
            candidate_pairs=candidates,
            reasons=decisions,
            blocked_pairs=blocked,
            estimated_call_count=len(candidates),
        )

    # -- internals --------------------------------------------------------- #
    def _decide(
        self,
        pair: RequirementPair,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        pair_relations: list[RequirementRelation],
        deferred: list[DeferredCheck],
    ) -> GateDecision:
        reasons: list[GateReasonCode] = []

        # Block: missing basic fields -> cannot form a reliable comparison.
        if (
            not left.object_name
            or not right.object_name
            or not left.department
            or not right.department
        ):
            return GateDecision(
                pair=pair,
                should_invoke_llm=False,
                reason_codes=[GateReasonCode.NEEDS_EXTERNAL_DATA],
                note="缺少基本字段（对象或部门），无法形成可靠比较",
            )

        # Block: deferred check that needs external data. Scope the block to
        # pairs that actually involve that relation type — the global
        # "capacity unknown" deferred check is always present, but it must not
        # blanket-block every pair, otherwise the semantic layer never runs.
        for check in deferred:
            if check.rule_id in _EXTERNAL_DATA_DEFERRED:
                if any(
                    relation.relation_type is check.relation_type for relation in pair_relations
                ):
                    return GateDecision(
                        pair=pair,
                        should_invoke_llm=False,
                        reason_codes=[GateReasonCode.NEEDS_EXTERNAL_DATA],
                        note=(
                            f"延期检查 {check.rule_id}（{check.relation_type.value}）"
                            "需要外部数据，且本需求对已存在该类型确定性关系，不进入语义分析"
                        ),
                    )

        # Block: already a high-confidence deterministic conflict.
        for relation in pair_relations:
            if relation.relation_type in _CONFLICT_TYPES:
                if (
                    relation.confidence >= self._block_threshold
                    and not relation.requires_human_review
                ):
                    return GateDecision(
                        pair=pair,
                        should_invoke_llm=False,
                        reason_codes=[GateReasonCode.ALREADY_HIGH_CONFIDENCE],
                        note="确定性规则已高置信识别冲突，无需语义判断",
                    )
                if relation.requires_human_review:
                    reasons.append(GateReasonCode.HUMAN_REVIEW_FLAGGED)

        # Block: an approval request must never be answered by the model.
        if any(h in (left.raw_text + right.raw_text) for h in _APPROVAL_HINTS):
            return GateDecision(
                pair=pair,
                should_invoke_llm=False,
                reason_codes=[GateReasonCode.APPROVAL_REQUESTED],
                note="需求包含审批请求，模型不提供批准结论",
            )

        # Candidate: implicit duplicate (same object, different departments).
        if left.object_name == right.object_name and left.department != right.department:
            reasons.append(GateReasonCode.IMPLICIT_DUPLICATE)

        # Candidate: hidden objective conflict (allow vs block language).
        if self._hidden_objective_conflict(left, right):
            reasons.append(GateReasonCode.HIDDEN_OBJECTIVE_CONFLICT)

        # Candidate: implicit dependency (shared object/resource, no prerequisites).
        if self._implicit_dependency(left, right):
            reasons.append(GateReasonCode.IMPLICIT_DEPENDENCY)

        # Candidate: different natural-language expression of the same objective.
        if (
            left.action.value in (None, "unknown")
            and right.action.value in (None, "unknown")
            and (left.object_name == right.object_name)
        ):
            reasons.append(GateReasonCode.DIFFERENT_NATURAL_LANGUAGE)

        # Candidate: field link but no deterministic relation type.
        if not reasons and self._field_link_but_unknown(left, right, pair_relations):
            reasons.append(GateReasonCode.FIELD_LINK_BUT_TYPE_UNKNOWN)

        if reasons:
            # A human-review-flagged deterministic conflict also justifies LLM.
            if GateReasonCode.HUMAN_REVIEW_FLAGGED not in reasons and any(
                r.relation_type in _CONFLICT_TYPES and r.requires_human_review
                for r in pair_relations
            ):
                reasons.append(GateReasonCode.HUMAN_REVIEW_FLAGGED)
            return GateDecision(
                pair=pair,
                should_invoke_llm=True,
                reason_codes=reasons,
                note="；".join(code.value for code in reasons),
            )

        # Default: deterministic engine is sufficient; pure numeric computation.
        return GateDecision(
            pair=pair,
            should_invoke_llm=False,
            reason_codes=[GateReasonCode.PURE_NUMERIC_COMPUTATION],
            note="确定性规则已可覆盖，无需语义判断",
        )

    @staticmethod
    def _hidden_objective_conflict(
        left: NormalizedRequirement, right: NormalizedRequirement
    ) -> bool:
        if left.object_name != right.object_name:
            return False
        left_block = any(h in left.raw_text for h in _BLOCK_HINTS)
        left_allow = any(h in left.raw_text for h in _ALLOW_HINTS)
        right_block = any(h in right.raw_text for h in _BLOCK_HINTS)
        right_allow = any(h in right.raw_text for h in _ALLOW_HINTS)
        return (left_block and right_allow) or (left_allow and right_block)

    @staticmethod
    def _implicit_dependency(left: NormalizedRequirement, right: NormalizedRequirement) -> bool:
        no_prereq = not left.prerequisites and not right.prerequisites
        return no_prereq and has_implicit_dependency_signal(left, right)

    @staticmethod
    def _field_link_but_unknown(
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        pair_relations: list[RequirementRelation],
    ) -> bool:
        linked = (
            left.object_name == right.object_name
            or bool(left.responsible_departments & right.responsible_departments)
            or (
                left.spatial_scope is not None
                and right.spatial_scope is not None
                and bool(left.spatial_scope.region_codes & right.spatial_scope.region_codes)
            )
        )
        if not linked:
            return False
        # No deterministic relation of any kind between them yet.
        return not pair_relations


def has_implicit_dependency_signal(
    left: NormalizedRequirement, right: NormalizedRequirement
) -> bool:
    """Require actual ordering language; shared resources imply competition, not dependency."""

    text = f"{left.raw_text}\n{right.raw_text}"
    return any(hint in text for hint in _DEPENDENCY_HINTS)
