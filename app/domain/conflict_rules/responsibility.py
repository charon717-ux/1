"""Responsibility conflict rules (pairwise + unary)."""

from __future__ import annotations

from app.domain.comparison import normalize_name, normalized_names_match
from app.domain.conflict_rules.base import build_issue, build_relation
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)


def _same_matter(left: NormalizedRequirement, right: NormalizedRequirement) -> bool:
    """Both requirements demonstrably concern the same matter."""

    if (
        left.scenario_type
        and right.scenario_type
        and normalize_name(left.scenario_type) == normalize_name(right.scenario_type)
    ):
        return True
    return normalized_names_match(left.object_name, right.object_name)


class ResponsibilityMultipleExclusiveLeadsRule:
    """Two departments both claim exclusive lead over the same matter."""

    rule_id = "RESPONSIBILITY_MULTIPLE_EXCLUSIVE_LEADS"
    relation_type = RelationType.RESPONSIBILITY_CONFLICT
    description = "同一事项被两个部门同时声明为唯一牵头"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if not left.exclusive_lead or not right.exclusive_lead:
            return []
        if normalize_name(left.department) == normalize_name(right.department):
            return []
        if not _same_matter(left, right):
            return []
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["exclusive_lead", "department"],
                explanation=(
                    f"部门“{left.department}”与“{right.department}”针对同一事项"
                    "均声明唯一牵头，牵头职责存在冲突，需要上级协调确认。"
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.9,
                evidence_values={
                    "left_department": left.department,
                    "right_department": right.department,
                    "left_scenario_type": left.scenario_type,
                    "right_scenario_type": right.scenario_type,
                    "left_object_name": left.object_name,
                    "right_object_name": right.object_name,
                },
                requires_human_review=True,
            )
        ]


class ResponsibilityApprovalOwnershipConflictRule:
    """Two departments both claim sole approval authority on the same matter."""

    rule_id = "RESPONSIBILITY_APPROVAL_OWNERSHIP_CONFLICT"
    relation_type = RelationType.RESPONSIBILITY_CONFLICT
    description = "同一事项被两个部门同时声明独占审批权"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if not left.claims_sole_approval or not right.claims_sole_approval:
            return []
        if normalize_name(left.department) == normalize_name(right.department):
            return []
        if not _same_matter(left, right):
            return []
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["claims_sole_approval", "department"],
                explanation=(
                    f"部门“{left.department}”与“{right.department}”针对同一事项"
                    "均声明独占审批权，审批归属存在冲突，需要上级协调确认。"
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.9,
                evidence_values={
                    "left_department": left.department,
                    "right_department": right.department,
                    "left_scenario_type": left.scenario_type,
                    "right_scenario_type": right.scenario_type,
                    "left_object_name": left.object_name,
                    "right_object_name": right.object_name,
                },
                requires_human_review=True,
            )
        ]


class ResponsibilityMissingLeadRule:
    """A requirement needs a formal outcome but names no responsible department."""

    rule_id = "RESPONSIBILITY_MISSING_LEAD"
    relation_type = RelationType.RESPONSIBILITY_CONFLICT
    description = "需求要求正式处置结果但未指定任何责任部门"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        if requirement.responsible_departments:
            return []
        if not requirement.requires_formal_outcome:
            return []
        return [
            build_issue(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                requirement=requirement,
                affected_fields=["responsible_departments"],
                explanation=(
                    f"需求 {requirement.requirement_id} 要求产生正式处置结果"
                    "（如审批、验收），但未指定任何责任部门，无法落实责任主体。"
                ),
                severity=RelationSeverity.HIGH,
                confidence=0.9,
                evidence_values={
                    "requires_formal_outcome": True,
                    "responsible_departments": [],
                    "department": requirement.department,
                },
                requires_human_review=True,
            )
        ]
