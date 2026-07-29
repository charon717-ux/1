"""Spatial conflict rules (named-area based, no geometry in phase 2)."""

from __future__ import annotations

from app.domain.comparison import (
    required_area_in_excluded,
    spatial_scopes_overlap,
    time_windows_overlap,
)
from app.domain.conflict_rules.base import build_relation
from app.schemas.requirement_analysis import NormalizedRequirement, RequirementAction
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
)

_ACTIVE_ACTIONS = frozenset(
    {RequirementAction.ALLOW, RequirementAction.OPERATE, RequirementAction.BUILD}
)


class SpatialAllowProhibitOverlapRule:
    """A prohibition and an active requirement overlap in space.

    Time semantics: disjoint time windows suppress the conflict; unknown time
    keeps the conflict but flags it for human review.
    """

    rule_id = "SPATIAL_ALLOW_PROHIBIT_OVERLAP"
    relation_type = RelationType.SPATIAL_CONFLICT
    description = "禁止类需求与允许/运行/建设类需求空间范围重叠"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if left.action is RequirementAction.PROHIBIT and right.action in _ACTIVE_ACTIONS:
            prohibiting, active = left, right
        elif right.action is RequirementAction.PROHIBIT and left.action in _ACTIVE_ACTIONS:
            prohibiting, active = right, left
        else:
            return []

        if spatial_scopes_overlap(prohibiting.spatial_scope, active.spatial_scope) is not True:
            return []
        time_overlap = time_windows_overlap(prohibiting.time_window, active.time_window)
        if time_overlap is False:
            return []
        needs_review = time_overlap is None
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["action", "spatial_scope"],
                explanation=(
                    f"需求 {prohibiting.requirement_id}（禁止）与需求 "
                    f"{active.requirement_id}（{active.action.value}）空间范围"
                    "重叠。"
                    + (
                        "双方时间信息不完整，无法排除时间错开的可能，需人工复核。"
                        if needs_review
                        else "且时间窗口未错开，构成空间性冲突。"
                    )
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.75 if needs_review else 0.9,
                evidence_values={
                    "prohibiting_id": prohibiting.requirement_id,
                    "active_id": active.requirement_id,
                    "prohibiting_scope": _scope_repr(prohibiting),
                    "active_scope": _scope_repr(active),
                    "time_overlap": time_overlap,
                },
                requires_human_review=needs_review,
            )
        ]


class SpatialRequiredExcludedOverlapRule:
    """One side requires named areas that the other side explicitly excludes."""

    rule_id = "SPATIAL_REQUIRED_EXCLUDED_OVERLAP"
    relation_type = RelationType.SPATIAL_CONFLICT
    description = "一方要求使用的区域被另一方显式排除"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for requiring, excluding in ((left, right), (right, left)):
            hits = required_area_in_excluded(requiring.spatial_scope, excluding.spatial_scope)
            if not hits:
                continue
            relations.append(
                build_relation(
                    rule_id=self.rule_id,
                    relation_type=self.relation_type,
                    left=left,
                    right=right,
                    conflicting_fields=[
                        "spatial_scope.named_areas",
                        "spatial_scope.excluded_areas",
                    ],
                    explanation=(
                        f"需求 {requiring.requirement_id} 需要使用的区域 "
                        f"{sorted(hits)} 被需求 {excluding.requirement_id} "
                        "显式排除，存在空间性冲突。"
                    ),
                    severity=RelationSeverity.HIGH,
                    confidence=0.9,
                    evidence_values={
                        "requiring_id": requiring.requirement_id,
                        "excluding_id": excluding.requirement_id,
                        "overlapping_areas": sorted(hits),
                    },
                    requires_human_review=False,
                )
            )
        return relations


class SpatialExclusiveUseOverlapRule:
    """One side claims exclusive use of an area the other side also occupies."""

    rule_id = "SPATIAL_EXCLUSIVE_USE_OVERLAP"
    relation_type = RelationType.SPATIAL_CONFLICT
    description = "独占使用的空间范围与另一需求的空间范围重叠"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        left_exclusive = left.spatial_scope is not None and left.spatial_scope.exclusive_use
        right_exclusive = right.spatial_scope is not None and right.spatial_scope.exclusive_use
        if not left_exclusive and not right_exclusive:
            return []
        if spatial_scopes_overlap(left.spatial_scope, right.spatial_scope) is not True:
            return []
        time_overlap = time_windows_overlap(left.time_window, right.time_window)
        if time_overlap is False:
            return []
        needs_review = time_overlap is None
        exclusive_ids = [
            requirement.requirement_id
            for requirement, flag in ((left, left_exclusive), (right, right_exclusive))
            if flag
        ]
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["spatial_scope", "spatial_scope.exclusive_use"],
                explanation=(
                    f"需求 {'、'.join(exclusive_ids)} 声明对空间范围独占使用，"
                    "但另一条需求的空间范围与其重叠。"
                    + ("时间信息不完整，需人工复核。" if needs_review else "")
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.7 if needs_review else 0.85,
                evidence_values={
                    "exclusive_requirement_ids": exclusive_ids,
                    "left_scope": _scope_repr(left),
                    "right_scope": _scope_repr(right),
                    "time_overlap": time_overlap,
                },
                requires_human_review=needs_review,
            )
        ]


def _scope_repr(requirement: NormalizedRequirement) -> dict[str, object]:
    scope = requirement.spatial_scope
    if scope is None:
        return {"region_codes": [], "named_areas": [], "excluded_areas": []}
    return {
        "region_codes": sorted(scope.region_codes),
        "named_areas": sorted(scope.named_areas),
        "excluded_areas": sorted(scope.excluded_areas),
        "exclusive_use": scope.exclusive_use,
    }
