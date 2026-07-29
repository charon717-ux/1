"""Resource conflict rules.

``RESOURCE_CAPACITY_EXCEEDED`` is designed but *deferred*: the current data
model has no trustworthy capacity source, so the rule is registered as a
:class:`~app.schemas.requirement_relations.DeferredCheck` instead of being
faked with guessed capacities.
"""

from __future__ import annotations

from app.domain.comparison import (
    normalize_name,
    resource_claims_match,
    time_windows_overlap,
)
from app.domain.conflict_rules.base import build_relation
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    ResourceUsageMode,
)
from app.schemas.requirement_relations import (
    DeferredCheck,
    RelationSeverity,
    RelationType,
    RequirementRelation,
)

RESOURCE_CAPACITY_EXCEEDED_DEFERRED = DeferredCheck(
    rule_id="RESOURCE_CAPACITY_EXCEEDED",
    relation_type=RelationType.RESOURCE_CONFLICT,
    reason=(
        "当前数据模型缺少可信的资源容量来源（如起降场吞吐量、频谱带宽上限），"
        "无法在不虚构数据的前提下执行容量校验，规则已设计但延期启用。"
    ),
)


class ResourceExclusiveDoubleBookingRule:
    """Two exclusive claims on one identified resource with compatible time."""

    rule_id = "RESOURCE_EXCLUSIVE_DOUBLE_BOOKING"
    relation_type = RelationType.RESOURCE_CONFLICT
    description = "同一资源被两条需求同时要求独占使用"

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
                if (
                    left_claim.usage_mode is not ResourceUsageMode.EXCLUSIVE
                    or right_claim.usage_mode is not ResourceUsageMode.EXCLUSIVE
                ):
                    continue
                time_overlap = time_windows_overlap(left.time_window, right.time_window)
                if time_overlap is False:
                    continue
                needs_review = time_overlap is None
                relations.append(
                    build_relation(
                        rule_id=self.rule_id,
                        relation_type=self.relation_type,
                        left=left,
                        right=right,
                        conflicting_fields=["resources", "resources.usage_mode"],
                        explanation=(
                            f"资源 {left_claim.resource_type}/"
                            f"{left_claim.resource_id} 被两条需求同时要求独占使用。"
                            + (
                                "双方时间信息不完整，无法确认是否错峰，需人工复核。"
                                if needs_review
                                else "且时间窗口未错开，构成资源双重占用。"
                            )
                        ),
                        severity=RelationSeverity.CRITICAL,
                        confidence=0.75 if needs_review else 0.95,
                        evidence_values={
                            "resource_type": left_claim.resource_type,
                            "resource_id": left_claim.resource_id,
                            "left_purpose": left_claim.purpose,
                            "right_purpose": right_claim.purpose,
                            "time_overlap": time_overlap,
                        },
                        requires_human_review=needs_review,
                    )
                )
        return relations


class ResourceIncompatibleUseRule:
    """One identified resource claimed for explicitly different purposes."""

    rule_id = "RESOURCE_INCOMPATIBLE_USE"
    relation_type = RelationType.RESOURCE_CONFLICT
    description = "同一资源被声明用于不同用途，可能存在用途不兼容"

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
                if not left_claim.purpose or not right_claim.purpose:
                    continue
                if normalize_name(left_claim.purpose) == normalize_name(right_claim.purpose):
                    continue
                # Pure double-booking is already covered by the exclusive rule.
                if (
                    left_claim.usage_mode is ResourceUsageMode.EXCLUSIVE
                    and right_claim.usage_mode is ResourceUsageMode.EXCLUSIVE
                ):
                    continue
                relations.append(
                    build_relation(
                        rule_id=self.rule_id,
                        relation_type=self.relation_type,
                        left=left,
                        right=right,
                        conflicting_fields=["resources.purpose"],
                        explanation=(
                            f"资源 {left_claim.resource_type}/"
                            f"{left_claim.resource_id} 被声明用于两种不同用途"
                            f"（“{left_claim.purpose}” 与 “{right_claim.purpose}”），"
                            "用途是否兼容需人工判断。"
                        ),
                        severity=RelationSeverity.MEDIUM,
                        confidence=0.6,
                        evidence_values={
                            "resource_type": left_claim.resource_type,
                            "resource_id": left_claim.resource_id,
                            "left_purpose": left_claim.purpose,
                            "right_purpose": right_claim.purpose,
                        },
                        requires_human_review=True,
                    )
                )
        return relations
