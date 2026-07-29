"""Dependency detection rules.

Every dependency relation stores ``prerequisite_id`` / ``dependent_id`` in
``evidence_values`` so the dependency graph builder can create directed edges
without re-deriving direction.
"""

from __future__ import annotations

from app.domain.comparison import normalize_name, normalized_names_match
from app.domain.conflict_rules.base import build_relation
from app.schemas.requirement_analysis import NormalizedRequirement, RequirementAction
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
)

_EMERGENCY_PLAN_MARKER = "应急预案"
_AUTHORIZATION_MARKERS = ("授权", "数据共享协议")


def _build_dependency(
    *,
    rule_id: str,
    left: NormalizedRequirement,
    right: NormalizedRequirement,
    prerequisite: NormalizedRequirement,
    dependent: NormalizedRequirement,
    explanation: str,
    conflicting_fields: list[str],
    confidence: float,
    extra_evidence: dict[str, object] | None = None,
) -> RequirementRelation:
    evidence: dict[str, object] = {
        "prerequisite_id": prerequisite.requirement_id,
        "dependent_id": dependent.requirement_id,
    }
    if extra_evidence:
        evidence.update(extra_evidence)
    return build_relation(
        rule_id=rule_id,
        relation_type=RelationType.DEPENDENCY,
        left=left,
        right=right,
        conflicting_fields=conflicting_fields,
        explanation=explanation,
        severity=RelationSeverity.MEDIUM,
        confidence=confidence,
        evidence_values=evidence,
        requires_human_review=False,
    )


class DependencyExplicitReferenceRule:
    """The dependent's prerequisites explicitly reference the other id."""

    rule_id = "DEPENDENCY_EXPLICIT_REFERENCE"
    relation_type = RelationType.DEPENDENCY
    description = "需求前置条件中显式引用另一条需求的标识"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for dependent, prerequisite in ((left, right), (right, left)):
            if (
                prerequisite.requirement_id not in dependent.prerequisites
                and prerequisite.source_requirement_id not in dependent.prerequisites
            ):
                continue
            relations.append(
                _build_dependency(
                    rule_id=self.rule_id,
                    left=left,
                    right=right,
                    prerequisite=prerequisite,
                    dependent=dependent,
                    conflicting_fields=["prerequisites"],
                    explanation=(
                        f"需求 {dependent.requirement_id} 在前置条件中显式引用了"
                        f"需求 {prerequisite.requirement_id}，构成依赖关系。"
                    ),
                    confidence=0.95,
                )
            )
        return relations


class DependencyOperationRequiresSiteRule:
    """An OPERATE requirement depends on a BUILD requirement for the same object."""

    rule_id = "DEPENDENCY_OPERATION_REQUIRES_SITE"
    relation_type = RelationType.DEPENDENCY
    description = "运营类需求依赖同一对象的建设类需求先行完成"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for dependent, prerequisite in ((left, right), (right, left)):
            if dependent.action is not RequirementAction.OPERATE:
                continue
            if prerequisite.action is not RequirementAction.BUILD:
                continue
            if not normalized_names_match(dependent.object_name, prerequisite.object_name):
                continue
            relations.append(
                _build_dependency(
                    rule_id=self.rule_id,
                    left=left,
                    right=right,
                    prerequisite=prerequisite,
                    dependent=dependent,
                    conflicting_fields=["action", "object_name"],
                    explanation=(
                        f"需求 {dependent.requirement_id} 计划运营"
                        f"“{dependent.object_name}”，依赖需求 "
                        f"{prerequisite.requirement_id} 对同一对象的建设先行完成。"
                    ),
                    confidence=0.85,
                    extra_evidence={
                        "dependent_object": dependent.object_name,
                        "prerequisite_object": prerequisite.object_name,
                    },
                )
            )
        return relations


class DependencyOperationRequiresEmergencyPlanRule:
    """An OPERATE requirement lists an emergency-plan prerequisite that another
    requirement provides."""

    rule_id = "DEPENDENCY_OPERATION_REQUIRES_EMERGENCY_PLAN"
    relation_type = RelationType.DEPENDENCY
    description = "运营类需求依赖应急预案类需求先行落实"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for dependent, prerequisite in ((left, right), (right, left)):
            if dependent.action is not RequirementAction.OPERATE:
                continue
            if not prerequisite.object_name:
                continue
            if _EMERGENCY_PLAN_MARKER not in normalize_name(prerequisite.object_name):
                continue
            matched = _matched_prerequisite_names(dependent, prerequisite)
            if not matched:
                continue
            relations.append(
                _build_dependency(
                    rule_id=self.rule_id,
                    left=left,
                    right=right,
                    prerequisite=prerequisite,
                    dependent=dependent,
                    conflicting_fields=["prerequisites", "object_name"],
                    explanation=(
                        f"需求 {dependent.requirement_id} 的前置条件"
                        f"{sorted(matched)} 与需求 {prerequisite.requirement_id} "
                        f"提供的应急预案“{prerequisite.object_name}”匹配，"
                        "运营需依赖应急预案先行落实。"
                    ),
                    confidence=0.85,
                    extra_evidence={"matched_prerequisites": sorted(matched)},
                )
            )
        return relations


class DependencyDataShareRequiresAuthorizationRule:
    """A SHARE requirement lists an authorization prerequisite that another
    requirement provides."""

    rule_id = "DEPENDENCY_DATA_SHARE_REQUIRES_AUTHORIZATION"
    relation_type = RelationType.DEPENDENCY
    description = "数据共享类需求依赖授权/协议类需求先行完成"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        relations: list[RequirementRelation] = []
        for dependent, prerequisite in ((left, right), (right, left)):
            if dependent.action is not RequirementAction.SHARE:
                continue
            if not prerequisite.object_name:
                continue
            normalized_object = normalize_name(prerequisite.object_name)
            if not any(marker in normalized_object for marker in _AUTHORIZATION_MARKERS):
                continue
            matched = _matched_prerequisite_names(dependent, prerequisite)
            if not matched:
                continue
            relations.append(
                _build_dependency(
                    rule_id=self.rule_id,
                    left=left,
                    right=right,
                    prerequisite=prerequisite,
                    dependent=dependent,
                    conflicting_fields=["prerequisites", "object_name"],
                    explanation=(
                        f"需求 {dependent.requirement_id} 的数据共享前置条件"
                        f"{sorted(matched)} 与需求 {prerequisite.requirement_id} "
                        f"提供的“{prerequisite.object_name}”匹配，"
                        "共享需依赖授权先行完成。"
                    ),
                    confidence=0.85,
                    extra_evidence={"matched_prerequisites": sorted(matched)},
                )
            )
        return relations


def _matched_prerequisite_names(
    dependent: NormalizedRequirement, prerequisite: NormalizedRequirement
) -> set[str]:
    """Prerequisite entries of ``dependent`` matching the other object name."""

    if not prerequisite.object_name:
        return set()
    target = normalize_name(prerequisite.object_name)
    return {entry for entry in dependent.prerequisites if normalize_name(entry) == target}
