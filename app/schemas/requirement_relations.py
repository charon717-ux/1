"""Relation and analysis result models for deterministic conflict analysis.

Every relation produced by the deterministic engine must be explainable:
which requirements, which fields, which rule, which compared values, and
whether a human needs to review the finding.

Unary findings (e.g. information gaps on a single requirement) are modeled
as :class:`RequirementIssue` instead of faking a second requirement id in a
pairwise :class:`RequirementRelation`.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from app.schemas.requirement_analysis import AnalysisModel, NormalizedRequirement


class RelationType(StrEnum):
    DUPLICATE = "duplicate"
    SPATIAL_CONFLICT = "spatial_conflict"
    TEMPORAL_CONFLICT = "temporal_conflict"
    RESOURCE_CONFLICT = "resource_conflict"
    RESPONSIBILITY_CONFLICT = "responsibility_conflict"
    POLICY_CONFLICT = "policy_conflict"
    DEPENDENCY = "dependency"
    INFORMATION_GAP = "information_gap"
    #: Produced only by the semantic layer (judgment_source=llm); the
    #: deterministic engine never emits this type.
    OBJECTIVE_CONFLICT = "objective_conflict"


class RelationSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class JudgmentSource(StrEnum):
    RULE = "rule"
    LLM = "llm"
    RULE_AND_LLM = "rule_and_llm"
    HUMAN = "human"


def deterministic_relation_id(
    *,
    rule_id: str,
    relation_type: RelationType,
    requirement_ids: tuple[str, ...],
    conflicting_fields: list[str],
) -> str:
    """Stable relation id: identical inputs always produce the same id."""

    payload = json.dumps(
        {
            "rule_id": rule_id,
            "relation_type": relation_type.value,
            "requirement_ids": list(requirement_ids),
            "conflicting_fields": sorted(conflicting_fields),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"rel-{digest}"


class RequirementRelation(AnalysisModel):
    """A pairwise relation between two requirements found by one rule."""

    relation_id: str = Field(min_length=1, max_length=128)
    relation_type: RelationType
    requirement_ids: tuple[str, str]

    conflicting_fields: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=2000)
    severity: RelationSeverity
    confidence: float = Field(ge=0.0, le=1.0)
    judgment_source: JudgmentSource = JudgmentSource.RULE

    rule_id: str = Field(min_length=1, max_length=128)
    evidence_values: dict[str, object] = Field(default_factory=dict)
    requires_human_review: bool = False

    @model_validator(mode="after")
    def validate_pair(self) -> Self:
        left, right = self.requirement_ids
        if left == right:
            raise ValueError("a relation must reference two distinct requirements")
        return self


class RequirementIssue(AnalysisModel):
    """A unary finding on a single requirement (e.g. information gap)."""

    issue_id: str = Field(min_length=1, max_length=128)
    relation_type: RelationType
    requirement_id: str = Field(min_length=1, max_length=128)

    affected_fields: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=2000)
    severity: RelationSeverity
    confidence: float = Field(ge=0.0, le=1.0)
    judgment_source: JudgmentSource = JudgmentSource.RULE

    rule_id: str = Field(min_length=1, max_length=128)
    evidence_values: dict[str, object] = Field(default_factory=dict)
    requires_human_review: bool = True


def deterministic_issue_id(
    *,
    rule_id: str,
    requirement_id: str,
    affected_fields: list[str],
) -> str:
    payload = json.dumps(
        {
            "rule_id": rule_id,
            "requirement_id": requirement_id,
            "affected_fields": sorted(affected_fields),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"iss-{digest}"


class DependencyEdge(AnalysisModel):
    prerequisite_id: str = Field(min_length=1, max_length=128)
    dependent_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=1000)
    rule_id: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_no_self_dependency(self) -> Self:
        if self.prerequisite_id == self.dependent_id:
            raise ValueError("self-dependencies are not allowed")
        return self


class DependencyGraph(AnalysisModel):
    node_ids: list[str] = Field(default_factory=list)
    edges: list[DependencyEdge] = Field(default_factory=list)
    topological_order: list[str] = Field(default_factory=list)
    cycles: list[list[str]] = Field(default_factory=list)
    unordered_reason: str | None = Field(default=None, max_length=500)


class DeferredCheck(AnalysisModel):
    """A rule that is designed but cannot run reliably on current data."""

    rule_id: str = Field(min_length=1, max_length=128)
    relation_type: RelationType
    reason: str = Field(min_length=1, max_length=500)


class ConflictAnalysisSummary(AnalysisModel):
    conflict_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    dependency_count: int = Field(ge=0)
    information_gap_count: int = Field(ge=0)
    policy_conflict_count: int = Field(ge=0)
    human_review_count: int = Field(ge=0)
    relations_by_type: dict[str, int] = Field(default_factory=dict)


class ConflictAnalysisRequest(AnalysisModel):
    requirement_ids: list[str] = Field(min_length=1, max_length=50)
    include_information_gaps: bool = True


class ConflictAnalysisResponse(AnalysisModel):
    analysis_id: str = Field(min_length=1, max_length=128)
    analyzed_at: datetime
    engine_version: str = Field(min_length=1, max_length=32)
    requirement_count: int = Field(ge=0)
    normalized_requirements: list[NormalizedRequirement] = Field(default_factory=list)
    relations: list[RequirementRelation] = Field(default_factory=list)
    issues: list[RequirementIssue] = Field(default_factory=list)
    dependency_graph: DependencyGraph
    summary: ConflictAnalysisSummary
    deferred_checks: list[DeferredCheck] = Field(default_factory=list)
