"""Information gap rules (unary).

These rules never assert conflicts; they flag missing information that blocks
other deterministic checks, so reviewers know *why* a check could not run.
"""

from __future__ import annotations

from app.domain.conflict_rules.base import build_issue
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    PolicyConstraintKind,
)
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementIssue,
)


class InformationGapSpatialRule:
    rule_id = "INFORMATION_GAP_SPATIAL"
    relation_type = RelationType.INFORMATION_GAP
    description = "需求缺少可比较的空间范围信息"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        scope = requirement.spatial_scope
        if scope is not None and not scope.is_empty():
            return []
        return [
            build_issue(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                requirement=requirement,
                affected_fields=["spatial_scope"],
                explanation=(
                    f"需求 {requirement.requirement_id} 缺少结构化空间范围"
                    "（区域代码或命名区域），空间类冲突检测无法对其生效。"
                ),
                severity=RelationSeverity.LOW,
                confidence=1.0,
                evidence_values={
                    "has_scope": scope is not None,
                    "description": scope.description if scope else None,
                },
                requires_human_review=True,
            )
        ]


class InformationGapTemporalRule:
    rule_id = "INFORMATION_GAP_TEMPORAL"
    relation_type = RelationType.INFORMATION_GAP
    description = "需求缺少可比较的时间窗口信息"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        window = requirement.time_window
        if window is not None and (
            window.has_date_range() or window.has_clock_range() or window.day_types
        ):
            return []
        return [
            build_issue(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                requirement=requirement,
                affected_fields=["time_window"],
                explanation=(
                    f"需求 {requirement.requirement_id} 缺少结构化时间窗口"
                    "（日期区间、时段或日型），时间类冲突检测无法对其生效。"
                ),
                severity=RelationSeverity.LOW,
                confidence=1.0,
                evidence_values={
                    "has_window": window is not None,
                    "description": window.description if window else None,
                },
                requires_human_review=True,
            )
        ]


class InformationGapResourceIdentityRule:
    rule_id = "INFORMATION_GAP_RESOURCE_IDENTITY"
    relation_type = RelationType.INFORMATION_GAP
    description = "资源声明缺少可比对的资源标识"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        anonymous = [
            claim.resource_type for claim in requirement.resources if claim.resource_id is None
        ]
        if not anonymous:
            return []
        return [
            build_issue(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                requirement=requirement,
                affected_fields=["resources.resource_id"],
                explanation=(
                    f"需求 {requirement.requirement_id} 的资源声明"
                    f"{sorted(set(anonymous))} 缺少资源标识，"
                    "资源冲突检测只能跳过这些声明。"
                ),
                severity=RelationSeverity.LOW,
                confidence=1.0,
                evidence_values={"resource_types_without_id": sorted(set(anonymous))},
                requires_human_review=True,
            )
        ]


class InformationGapResponsibilityRule:
    """No responsible department and no formal outcome required.

    (The formal-outcome case is covered by ``RESPONSIBILITY_MISSING_LEAD``;
    the two rules partition the condition so one situation fires one rule.)
    """

    rule_id = "INFORMATION_GAP_RESPONSIBILITY"
    relation_type = RelationType.INFORMATION_GAP
    description = "需求未指定责任部门（非正式处置类）"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        if requirement.responsible_departments:
            return []
        if requirement.requires_formal_outcome:
            return []
        return [
            build_issue(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                requirement=requirement,
                affected_fields=["responsible_departments"],
                explanation=(
                    f"需求 {requirement.requirement_id} 未指定责任部门，"
                    "职责类冲突检测无法对其生效，建议补充责任主体。"
                ),
                severity=RelationSeverity.LOW,
                confidence=1.0,
                evidence_values={"department": requirement.department},
                requires_human_review=True,
            )
        ]


class InformationGapPolicyEvidenceRule:
    """Soft constraints (ENCOURAGE/SHOULD) cited without available evidence.

    (Hard constraints are covered by ``POLICY_REQUIREMENT_MISSING_EVIDENCE``.)
    """

    rule_id = "INFORMATION_GAP_POLICY_EVIDENCE"
    relation_type = RelationType.INFORMATION_GAP
    description = "非强制政策约束缺少政策依据"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        issues: list[RequirementIssue] = []
        for constraint in requirement.policy_constraints:
            if constraint.kind not in (
                PolicyConstraintKind.ENCOURAGE,
                PolicyConstraintKind.SHOULD,
            ):
                continue
            if constraint.evidence_available:
                continue
            issues.append(
                build_issue(
                    rule_id=self.rule_id,
                    relation_type=self.relation_type,
                    requirement=requirement,
                    affected_fields=[f"policy_constraints.{constraint.constraint_id}"],
                    explanation=(
                        f"需求 {requirement.requirement_id} 引用的政策约束"
                        f"“{constraint.subject}”（{constraint.kind.value}）"
                        "未附政策依据，建议补充引用来源。"
                    ),
                    severity=RelationSeverity.LOW,
                    confidence=1.0,
                    evidence_values={
                        "constraint_id": constraint.constraint_id,
                        "kind": constraint.kind.value,
                        "subject": constraint.subject,
                    },
                    requires_human_review=True,
                )
            )
        return issues
