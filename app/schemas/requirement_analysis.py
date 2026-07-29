"""Normalized requirement models for deterministic cross-department analysis.

These models are analysis-only projections of :class:`app.schemas.domain.RequirementDraft`.
They never replace the interview draft model; an adapter converts drafts into
``NormalizedRequirement`` instances so deterministic rules can compare
structured fields without guessing missing values.

Design principles:

* keep the original text (``raw_text``) for human review;
* rules only compare normalized fields;
* unknown values stay ``None`` / ``unknown`` — the adapter must never invent data;
* every unreliable mapping is recorded in ``missing_fields``.
"""

from __future__ import annotations

from datetime import date, time
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AnalysisModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequirementAction(StrEnum):
    """Normalized intent of a requirement, mapped from a finite vocabulary."""

    ALLOW = "allow"
    RESTRICT = "restrict"
    PROHIBIT = "prohibit"
    REQUIRE = "require"
    BUILD = "build"
    OPERATE = "operate"
    SHARE = "share"
    UNKNOWN = "unknown"


class DayType(StrEnum):
    WEEKDAY = "weekday"
    WEEKEND = "weekend"
    HOLIDAY = "holiday"


class TimeWindow(AnalysisModel):
    """A comparable time window; any component may be unknown (``None``)."""

    start_date: date | None = None
    end_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    day_types: frozenset[DayType] = Field(default_factory=frozenset)
    description: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.start_date > self.end_date
        ):
            raise ValueError("start_date must not be later than end_date")
        return self

    @property
    def crosses_midnight(self) -> bool:
        return (
            self.start_time is not None
            and self.end_time is not None
            and self.end_time <= self.start_time
        )

    def has_clock_range(self) -> bool:
        return self.start_time is not None and self.end_time is not None

    def has_date_range(self) -> bool:
        return self.start_date is not None or self.end_date is not None


class SpatialScope(AnalysisModel):
    """Named-area based spatial scope; no geometry in phase 2."""

    region_codes: frozenset[str] = Field(default_factory=frozenset)
    named_areas: frozenset[str] = Field(default_factory=frozenset)
    excluded_areas: frozenset[str] = Field(default_factory=frozenset)
    exclusive_use: bool = False
    description: str | None = Field(default=None, max_length=500)

    def is_empty(self) -> bool:
        return not self.region_codes and not self.named_areas


class ResourceUsageMode(StrEnum):
    EXCLUSIVE = "exclusive"
    SHARED = "shared"
    UNKNOWN = "unknown"


class ResourceClaim(AnalysisModel):
    """A claim on a resource (aircraft, landing site, corridor, dataset...)."""

    resource_type: str = Field(min_length=1, max_length=128)
    resource_id: str | None = Field(default=None, max_length=256)
    usage_mode: ResourceUsageMode = ResourceUsageMode.UNKNOWN
    purpose: str | None = Field(default=None, max_length=256)
    amount: float | None = Field(default=None, ge=0.0)
    unit: str | None = Field(default=None, max_length=32)


class PolicyConstraintKind(StrEnum):
    """Explicit, structured policy constraint strength (no free-text inference)."""

    ENCOURAGE = "encourage"
    SHOULD = "should"
    MUST = "must"
    PROHIBIT = "prohibit"


class PolicyConstraint(AnalysisModel):
    """A structured policy constraint carried by a requirement.

    Phase 2 only compares constraints that are already structured; it never
    derives constraints from policy full text.
    """

    constraint_id: str = Field(min_length=1, max_length=128)
    kind: PolicyConstraintKind
    subject: str = Field(min_length=1, max_length=256)
    policy_reference: str | None = Field(default=None, max_length=512)
    evidence_available: bool = False


class NormalizedRequirement(AnalysisModel):
    """Analysis-ready projection of a requirement draft."""

    requirement_id: str = Field(min_length=1, max_length=128)
    source_requirement_id: str = Field(min_length=1, max_length=128)
    department: str = Field(min_length=1, max_length=200)
    scenario_type: str | None = Field(default=None, max_length=128)

    action: RequirementAction = RequirementAction.UNKNOWN
    object_type: str | None = Field(default=None, max_length=128)
    object_name: str | None = Field(default=None, max_length=256)

    spatial_scope: SpatialScope | None = None
    time_window: TimeWindow | None = None
    operating_frequency: float | None = Field(default=None, ge=0.0)
    frequency_unit: str | None = Field(default=None, max_length=32)

    responsible_departments: frozenset[str] = Field(default_factory=frozenset)
    exclusive_lead: bool = False
    claims_sole_approval: bool = False
    requires_formal_outcome: bool = False
    collaborating_departments: frozenset[str] = Field(default_factory=frozenset)
    resources: list[ResourceClaim] = Field(default_factory=list)
    prerequisites: frozenset[str] = Field(default_factory=frozenset)
    constraints: frozenset[str] = Field(default_factory=frozenset)
    policy_constraints: list[PolicyConstraint] = Field(default_factory=list)

    raw_text: str = Field(min_length=1, max_length=8000)
    missing_fields: frozenset[str] = Field(default_factory=frozenset)

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if not self.requirement_id.strip():
            raise ValueError("requirement_id must not be blank")
        return self
