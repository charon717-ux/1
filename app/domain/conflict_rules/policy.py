"""Policy constraint rules.

Phase 2 only compares constraints that are already structured
(:class:`~app.schemas.requirement_analysis.PolicyConstraint`); it never
derives constraints from policy full text and never asks an LLM.
"""

from __future__ import annotations

from app.domain.comparison import normalize_name
from app.domain.conflict_rules.base import build_issue, build_relation
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    PolicyConstraintKind,
)
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)

_POSITIVE_KINDS = frozenset(
    {
        PolicyConstraintKind.ENCOURAGE,
        PolicyConstraintKind.SHOULD,
        PolicyConstraintKind.MUST,
    }
)


class PolicyAllowProhibitConflictRule:
    """A PROHIBIT constraint vs an ENCOURAGE/SHOULD/MUST constraint on one subject."""

    rule_id = "POLICY_ALLOW_PROHIBIT_CONFLICT"
    relation_type = RelationType.POLICY_CONFLICT
    description = "同一约束对象同时存在禁止类与鼓励/要求类政策约束"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for left_constraint in left.policy_constraints:
            for right_constraint in right.policy_constraints:
                if normalize_name(left_constraint.subject) != normalize_name(
                    right_constraint.subject
                ):
                    continue
                kinds = {left_constraint.kind, right_constraint.kind}
                if PolicyConstraintKind.PROHIBIT not in kinds:
                    continue
                positive = kinds & _POSITIVE_KINDS
                if not positive:
                    continue
                is_hard = PolicyConstraintKind.MUST in kinds
                relations.append(
                    build_relation(
                        rule_id=self.rule_id,
                        relation_type=self.relation_type,
                        left=left,
                        right=right,
                        conflicting_fields=["policy_constraints"],
                        explanation=(
                            f"约束对象“{left_constraint.subject}”同时存在禁止类"
                            f"约束与{'强制要求' if is_hard else '鼓励/应当'}类约束，"
                            "两条需求引用的政策口径互相矛盾。"
                        ),
                        severity=(RelationSeverity.CRITICAL if is_hard else RelationSeverity.HIGH),
                        confidence=0.9,
                        evidence_values={
                            "subject": left_constraint.subject,
                            "left_constraint_id": left_constraint.constraint_id,
                            "left_kind": left_constraint.kind.value,
                            "left_policy_reference": left_constraint.policy_reference,
                            "right_constraint_id": right_constraint.constraint_id,
                            "right_kind": right_constraint.kind.value,
                            "right_policy_reference": right_constraint.policy_reference,
                        },
                        requires_human_review=True,
                    )
                )
        return relations


class PolicyRequirementMissingEvidenceRule:
    """A hard constraint (MUST/PROHIBIT) is cited without available evidence."""

    rule_id = "POLICY_REQUIREMENT_MISSING_EVIDENCE"
    relation_type = RelationType.POLICY_CONFLICT
    description = "强制类政策约束缺少可核验的政策依据"

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]:
        issues: list[RequirementIssue] = []
        for constraint in requirement.policy_constraints:
            if constraint.kind not in (
                PolicyConstraintKind.MUST,
                PolicyConstraintKind.PROHIBIT,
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
                        f"需求 {requirement.requirement_id} 引用的强制类政策约束"
                        f"“{constraint.subject}”（{constraint.kind.value}）"
                        "未提供可核验的政策依据，需补充证据后再进入决策流程。"
                    ),
                    severity=RelationSeverity.MEDIUM,
                    confidence=0.9,
                    evidence_values={
                        "constraint_id": constraint.constraint_id,
                        "kind": constraint.kind.value,
                        "subject": constraint.subject,
                        "policy_reference": constraint.policy_reference,
                        "evidence_available": False,
                    },
                    requires_human_review=True,
                )
            )
        return issues
