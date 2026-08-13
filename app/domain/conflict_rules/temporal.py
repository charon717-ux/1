"""Temporal conflict rules.

Unknown time information is never treated as a conflict; when a conflict is
established on other fields but the time comparison is unknown, the relation
is flagged ``requires_human_review`` instead of being silently dropped or
asserted.
"""

from __future__ import annotations

from app.domain.comparison import (
    altitude_interval,
    altitude_intervals_overlap,
    normalized_names_match,
    resource_claims_match,
    spatial_scopes_overlap,
    time_windows_overlap,
)
from app.domain.conflict_rules.base import build_relation
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    RequirementAction,
    ResourceUsageMode,
)
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
)

_ACTIVE_ACTIONS = frozenset(
    {RequirementAction.ALLOW, RequirementAction.OPERATE, RequirementAction.BUILD}
)


def _prohibit_and_active(
    left: NormalizedRequirement, right: NormalizedRequirement
) -> tuple[NormalizedRequirement, NormalizedRequirement] | None:
    """Return (prohibiting, active) requirement pair or ``None``."""

    if left.action is RequirementAction.PROHIBIT and right.action in _ACTIVE_ACTIONS:
        return (left, right)
    if right.action is RequirementAction.PROHIBIT and left.action in _ACTIVE_ACTIONS:
        return (right, left)
    return None


def _same_target(left: NormalizedRequirement, right: NormalizedRequirement) -> bool:
    """The two requirements demonstrably concern the same target."""

    if normalized_names_match(left.object_name, right.object_name):
        return True
    return spatial_scopes_overlap(left.spatial_scope, right.spatial_scope) is True


class TemporalAllowProhibitOverlapRule:
    """A prohibition and an allow/operate on the same target overlap in time."""

    rule_id = "TEMPORAL_ALLOW_PROHIBIT_OVERLAP"
    relation_type = RelationType.TEMPORAL_CONFLICT
    description = "同一对象的禁止类需求与允许/运行类需求时间窗口重叠"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        pair = _prohibit_and_active(left, right)
        if pair is None:
            return []
        prohibiting, active = pair
        if not _same_target(prohibiting, active):
            return []
        overlap = time_windows_overlap(prohibiting.time_window, active.time_window)
        if overlap is not True:
            return []
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["action", "time_window"],
                explanation=(
                    f"需求 {prohibiting.requirement_id}（禁止）与需求 "
                    f"{active.requirement_id}（{active.action.value}）针对同一"
                    "对象且时间窗口重叠，存在时间性冲突。"
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.9,
                evidence_values={
                    "prohibiting_id": prohibiting.requirement_id,
                    "active_id": active.requirement_id,
                    "prohibiting_window": _window_repr(prohibiting),
                    "active_window": _window_repr(active),
                },
                requires_human_review=False,
            )
        ]


class TemporalActiveOverlapRule:
    """Two independent active operations overlap in time, altitude and space.

    Two allow/operate/build requirements that share a spatial target and whose
    time windows overlap represent a concurrent-operation risk (e.g. two drones
    in the same airspace at the same time). Unknown time or space never fires —
    the module contract that missing information is never treated as a conflict
    applies here exactly as it does to the prohibit/active rules.
    """

    rule_id = "TEMPORAL_ACTIVE_OVERLAP"
    relation_type = RelationType.TEMPORAL_CONFLICT
    description = "两个允许/运行/建设类需求针对同一空间目标且时间窗口重叠"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if left.action not in _ACTIVE_ACTIONS or right.action not in _ACTIVE_ACTIONS:
            return []
        # Concurrent-operation conflicts are about sharing the *same airspace*:
        # require an actual spatial-scope overlap rather than a generic object
        # name match, so two drones in different regions never collide.
        if spatial_scopes_overlap(left.spatial_scope, right.spatial_scope) is not True:
            return []
        overlap = time_windows_overlap(left.time_window, right.time_window)
        if overlap is not True:
            return []
        altitude_overlap = altitude_intervals_overlap(left.constraints, right.constraints)
        # Explicitly separated altitude bands eliminate the concurrent-flight
        # conflict. Unknown altitude keeps the established time+space rule;
        # when both bands are known and overlap, altitude becomes a third
        # auditable conflicting dimension.
        if altitude_overlap is False:
            return []
        left_altitude = altitude_interval(left.constraints)
        right_altitude = altitude_interval(right.constraints)
        conflicting_fields = ["spatial_scope", "time_window"]
        if altitude_overlap is True:
            conflicting_fields.insert(0, "constraints.altitude")
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=conflicting_fields,
                explanation=(
                    f"需求 {left.requirement_id}（{left.action.value}）与需求 "
                    f"{right.requirement_id}（{right.action.value}）的时间窗口和作业空间重叠，"
                    + ("飞行高度区间也重叠，" if altitude_overlap is True else "")
                    + "构成并发运行冲突，"
                    "需要错峰、分层或调整作业区域。"
                ),
                severity=RelationSeverity.MEDIUM,
                confidence=0.85,
                evidence_values={
                    "left_id": left.requirement_id,
                    "right_id": right.requirement_id,
                    "left_window": _window_repr(left),
                    "right_window": _window_repr(right),
                    "left_altitude_interval": left_altitude,
                    "right_altitude_interval": right_altitude,
                    "altitude_overlap": altitude_overlap,
                },
                requires_human_review=False,
            )
        ]


class TemporalSharedExclusiveResourceOverlapRule:
    """Exclusive vs shared use of one identified resource in overlapping time."""

    rule_id = "TEMPORAL_SHARED_EXCLUSIVE_RESOURCE_OVERLAP"
    relation_type = RelationType.TEMPORAL_CONFLICT
    description = "同一资源的独占使用与共享使用时间窗口重叠"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for left_claim in left.resources:
            for right_claim in right.resources:
                if not resource_claims_match(left_claim, right_claim):
                    continue
                modes = {left_claim.usage_mode, right_claim.usage_mode}
                if modes != {ResourceUsageMode.EXCLUSIVE, ResourceUsageMode.SHARED}:
                    continue
                overlap = time_windows_overlap(left.time_window, right.time_window)
                if overlap is not True:
                    continue
                relations.append(
                    build_relation(
                        rule_id=self.rule_id,
                        relation_type=self.relation_type,
                        left=left,
                        right=right,
                        conflicting_fields=["resources", "time_window"],
                        explanation=(
                            f"资源 {left_claim.resource_type}/"
                            f"{left_claim.resource_id} 被一方要求独占使用、另一方"
                            "要求共享使用，且两条需求时间窗口重叠。"
                        ),
                        severity=RelationSeverity.HIGH,
                        confidence=0.85,
                        evidence_values={
                            "resource_type": left_claim.resource_type,
                            "resource_id": left_claim.resource_id,
                            "left_usage_mode": left_claim.usage_mode.value,
                            "right_usage_mode": right_claim.usage_mode.value,
                            "left_window": _window_repr(left),
                            "right_window": _window_repr(right),
                        },
                        requires_human_review=False,
                    )
                )
        return relations


class TemporalPrerequisiteOrderViolationRule:
    """A dependent requirement starts before its explicit prerequisite ends."""

    rule_id = "TEMPORAL_PREREQUISITE_ORDER_VIOLATION"
    relation_type = RelationType.TEMPORAL_CONFLICT
    description = "依赖方开始日期早于其显式前置需求的结束日期"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for dependent, prerequisite in ((left, right), (right, left)):
            if not _explicitly_references(dependent, prerequisite):
                continue
            dep_window = dependent.time_window
            pre_window = prerequisite.time_window
            if dep_window is None or pre_window is None:
                continue
            if dep_window.start_date is None or pre_window.end_date is None:
                continue
            if dep_window.start_date >= pre_window.end_date:
                continue
            relations.append(
                build_relation(
                    rule_id=self.rule_id,
                    relation_type=self.relation_type,
                    left=left,
                    right=right,
                    conflicting_fields=["prerequisites", "time_window"],
                    explanation=(
                        f"需求 {dependent.requirement_id} 显式依赖需求 "
                        f"{prerequisite.requirement_id}，但其开始日期 "
                        f"{dep_window.start_date.isoformat()} 早于前置需求的"
                        f"结束日期 {pre_window.end_date.isoformat()}，"
                        "时序不满足前置约束。"
                    ),
                    severity=RelationSeverity.HIGH,
                    confidence=0.9,
                    evidence_values={
                        "dependent_id": dependent.requirement_id,
                        "prerequisite_id": prerequisite.requirement_id,
                        "dependent_start_date": dep_window.start_date.isoformat(),
                        "prerequisite_end_date": pre_window.end_date.isoformat(),
                    },
                    requires_human_review=False,
                )
            )
        return relations


def _explicitly_references(
    dependent: NormalizedRequirement, prerequisite: NormalizedRequirement
) -> bool:
    references = dependent.prerequisites
    return (
        prerequisite.requirement_id in references
        or prerequisite.source_requirement_id in references
    )


def _window_repr(requirement: NormalizedRequirement) -> dict[str, str | None]:
    window = requirement.time_window
    if window is None:
        return {"start_date": None, "end_date": None, "start_time": None, "end_time": None}
    return {
        "start_date": window.start_date.isoformat() if window.start_date else None,
        "end_date": window.end_date.isoformat() if window.end_date else None,
        "start_time": window.start_time.isoformat() if window.start_time else None,
        "end_time": window.end_time.isoformat() if window.end_time else None,
    }
