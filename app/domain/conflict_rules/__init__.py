"""Deterministic conflict rule registry.

``default_rules()`` / ``default_issue_rules()`` return fresh, deterministic
rule lists (sorted by ``rule_id`` inside the engine). ``deferred_checks()``
lists rules that are designed but cannot run reliably on current data — they
are reported honestly instead of being faked.
"""

from __future__ import annotations

from app.domain.conflict_rules.base import (
    ENGINE_VERSION,
    ConflictRule,
    DeterministicConflictEngine,
    EngineStats,
    IssueRule,
    RuleEvaluationError,
)
from app.domain.conflict_rules.dependency import (
    DependencyDataShareRequiresAuthorizationRule,
    DependencyExplicitReferenceRule,
    DependencyOperationRequiresEmergencyPlanRule,
    DependencyOperationRequiresSiteRule,
)
from app.domain.conflict_rules.duplicate import (
    DuplicateExactNormalizedRule,
    DuplicateHighFieldOverlapRule,
)
from app.domain.conflict_rules.information_gap import (
    InformationGapPolicyEvidenceRule,
    InformationGapResourceIdentityRule,
    InformationGapResponsibilityRule,
    InformationGapSpatialRule,
    InformationGapTemporalRule,
)
from app.domain.conflict_rules.policy import (
    PolicyAllowProhibitConflictRule,
    PolicyRequirementMissingEvidenceRule,
)
from app.domain.conflict_rules.resource import (
    RESOURCE_CAPACITY_EXCEEDED_DEFERRED,
    ResourceExclusiveDoubleBookingRule,
    ResourceIncompatibleUseRule,
)
from app.domain.conflict_rules.responsibility import (
    ResponsibilityApprovalOwnershipConflictRule,
    ResponsibilityMissingLeadRule,
    ResponsibilityMultipleExclusiveLeadsRule,
)
from app.domain.conflict_rules.spatial import (
    SpatialAllowProhibitOverlapRule,
    SpatialExclusiveUseOverlapRule,
    SpatialRequiredExcludedOverlapRule,
)
from app.domain.conflict_rules.temporal import (
    TemporalActiveOverlapRule,
    TemporalAllowProhibitOverlapRule,
    TemporalPrerequisiteOrderViolationRule,
    TemporalSharedExclusiveResourceOverlapRule,
)
from app.schemas.requirement_relations import DeferredCheck

__all__ = [
    "ENGINE_VERSION",
    "ConflictRule",
    "DeterministicConflictEngine",
    "EngineStats",
    "IssueRule",
    "RuleEvaluationError",
    "build_default_engine",
    "default_issue_rules",
    "default_rules",
    "deferred_checks",
]


def default_rules() -> list[ConflictRule]:
    """Pairwise rules enabled in phase 2 (15 rules)."""

    return [
        DuplicateExactNormalizedRule(),
        DuplicateHighFieldOverlapRule(),
        TemporalActiveOverlapRule(),
        TemporalAllowProhibitOverlapRule(),
        TemporalSharedExclusiveResourceOverlapRule(),
        TemporalPrerequisiteOrderViolationRule(),
        SpatialAllowProhibitOverlapRule(),
        SpatialRequiredExcludedOverlapRule(),
        SpatialExclusiveUseOverlapRule(),
        ResourceExclusiveDoubleBookingRule(),
        ResourceIncompatibleUseRule(),
        ResponsibilityMultipleExclusiveLeadsRule(),
        ResponsibilityApprovalOwnershipConflictRule(),
        DependencyExplicitReferenceRule(),
        DependencyOperationRequiresSiteRule(),
        DependencyOperationRequiresEmergencyPlanRule(),
        DependencyDataShareRequiresAuthorizationRule(),
        PolicyAllowProhibitConflictRule(),
    ]


def default_issue_rules() -> list[IssueRule]:
    """Unary rules enabled in phase 2 (7 rules)."""

    return [
        ResponsibilityMissingLeadRule(),
        PolicyRequirementMissingEvidenceRule(),
        InformationGapSpatialRule(),
        InformationGapTemporalRule(),
        InformationGapResourceIdentityRule(),
        InformationGapResponsibilityRule(),
        InformationGapPolicyEvidenceRule(),
    ]


def deferred_checks() -> list[DeferredCheck]:
    """Rules that are designed but honestly deferred (no reliable data source)."""

    return [RESOURCE_CAPACITY_EXCEEDED_DEFERRED]


def build_default_engine() -> DeterministicConflictEngine:
    return DeterministicConflictEngine(
        rules=default_rules(),
        issue_rules=default_issue_rules(),
    )
