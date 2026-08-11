"""Atomic fact schemas for F2.9.3 Hybrid Requirement Understanding.

An ``AtomicFact`` is the smallest unit of business information extracted by
the LLM from user input. Unlike interview-oriented ``ExtractedRequirementFields``,
facts capture granular operational parameters: frequency, time, altitude,
aircraft type, payload, geography, etc.

Every fact is traceable back to its source span via ``segment_id`` +
``source_start`` + ``source_end``. The segment-level coverage audit
(``CoverageReport``) ensures no input segment is silently dropped.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from app.constants import MAX_FACT_SOURCE_TEXT_CHARS, MAX_FACTS_PER_EXTRACTION
from app.schemas.domain import StrictModel

# ---------------------------------------------------------------------------
# Fact classification enums
# ---------------------------------------------------------------------------


class FactType(StrEnum):
    """Semantic category of an extracted business fact."""

    OPERATION_FREQUENCY = "operation_frequency"
    TIME_WINDOW = "time_window"
    ALTITUDE_CONSTRAINT = "altitude_constraint"
    ROUTE_CONSTRAINT = "route_constraint"
    GEOGRAPHIC_CONSTRAINT = "geographic_constraint"
    AIRCRAFT_TYPE = "aircraft_type"
    PAYLOAD = "payload"
    TASK_PRIORITY = "task_priority"
    TASK_TYPE = "task_type"
    RESPONSIBILITY = "responsibility"
    POLICY_REQUIREMENT = "policy_requirement"
    APPROVAL_REQUIREMENT = "approval_requirement"
    REPORTING_REQUIREMENT = "reporting_requirement"
    SAFETY_REQUIREMENT = "safety_requirement"
    ENVIRONMENTAL_CONSTRAINT = "environmental_constraint"
    GENERIC_REQUIREMENT = "generic_requirement"
    SOLUTION_PREFERENCE = "solution_preference"
    UNRESOLVED_FACT = "unresolved_fact"


class FactModality(StrEnum):
    """How firmly the user stated this fact."""

    REQUIRED = "required"       # "必须满足…", "要求…", "需要…"
    PREFERRED = "preferred"     # "最好…", "希望…", "建议…"
    PROPOSED = "proposed"       # "计划…", "打算…", "考虑…"
    TENTATIVE = "tentative"     # "暂时…", "不确定…", "可能…"
    UNKNOWN = "unknown"         # cannot determine from the source text


class FactOperation(StrEnum):
    """What this fact does to the existing requirement state."""

    ADD = "add"          # new fact, no prior equivalent exists
    UPDATE = "update"    # supersedes a matching prior fact
    REMOVE = "remove"    # deletes a matching prior fact entirely
    UNSET = "unset"      # explicitly sets a field to null/unknown
    KEEP = "keep"        # confirms an existing fact unchanged


# ---------------------------------------------------------------------------
# Atomic fact (LLM-extracted)
# ---------------------------------------------------------------------------


class AtomicFact(StrictModel):
    """One atomic business fact extracted from user input.

    Design invariants:
    - Every fact is traceable to its source span via segment_id + offsets.
    - ``raw_value`` is always ``str | None``; normalization is the Resolver's
      job (calling the deterministic parameter parser).
    - If structured typed values are needed later, use discriminated union
      schemas, never bare ``dict``.
    """

    # ---- Source traceability (MANDATORY) ----
    source_text: str = Field(min_length=1, max_length=MAX_FACT_SOURCE_TEXT_CHARS)
    segment_id: str = Field(min_length=1, max_length=64)
    source_start: int = Field(ge=0)   # char offset within the source text / segment
    source_end: int = Field(ge=0)     # exclusive, > source_start

    # ---- Business semantics ----
    fact_type: FactType
    raw_value: str | None = Field(default=None, max_length=1000)
    unit: str | None = Field(default=None, max_length=32)
    actor: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=500)
    modality: FactModality = FactModality.UNKNOWN
    operation: FactOperation = FactOperation.ADD
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_source_offsets(self) -> AtomicFact:
        if self.source_end <= self.source_start:
            raise ValueError(
                f"source_end ({self.source_end}) must be > source_start ({self.source_start})"
            )
        return self


class AtomicFactList(StrictModel):
    """Validated list of facts returned by the LLM extractor."""

    facts: list[AtomicFact] = Field(
        default_factory=list,
        min_length=0,
        max_length=MAX_FACTS_PER_EXTRACTION,
    )


# ---------------------------------------------------------------------------
# Segment-level coverage (post-extraction audit)
# ---------------------------------------------------------------------------


class SegmentDisposition(StrEnum):
    """How a deterministic input segment was handled after fact extraction."""

    COVERED_BY_FACT = "covered_by_fact"   # ≥1 AtomicFact references this segment
    CONTEXT = "context"                   # preamble / background / non-fact text
    INSTRUCTION = "instruction"           # "请分析", "请评估", etc.
    UNRESOLVED = "unresolved"             # neither covered nor classified — REQUIRES ACTION


class SegmentCoverage(StrictModel):
    """Coverage of one input segment after fact extraction."""

    segment_id: str = Field(min_length=1, max_length=64)
    segment_text_preview: str = Field(max_length=200)
    disposition: SegmentDisposition
    referencing_fact_indices: list[int] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=500)


class CoverageReport(StrictModel):
    """Post-extraction fidelity audit over ALL input segments.

    The coverage denominator is **deterministic segments**, not LLM-extracted
    facts. If the LLM misses 5 out of 10 segments, coverage reports 50% —
    not 100% as a fact-based denominator would falsely claim.
    """

    total_segments: int = Field(ge=0)
    segments: list[SegmentCoverage] = Field(default_factory=list)
    segment_coverage: float = Field(ge=0.0, le=1.0)
    unaccounted_count: int = Field(ge=0)
    unaccounted_segments: list[SegmentCoverage] = Field(default_factory=list)
    #: Maps ``str(fact_index)`` → list of segment indices that fact pulls from.
    fact_traceability: dict[str, list[int]] = Field(default_factory=dict)
    is_complete: bool = False  # True iff unaccounted_count == 0


# ---------------------------------------------------------------------------
# Tracked fact (stored in ConversationState)
# ---------------------------------------------------------------------------


class TrackedFactStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REMOVED = "removed"
    UNSET = "unset"


class TrackedFact(StrictModel):
    """A fact stored in ConversationState with lifecycle tracking.

    Wraps an ``AtomicFact`` with state-management metadata for multi-turn
    delta operations.
    """

    id: str = Field(min_length=1, max_length=64)  # uuid-like, generated on creation
    fact: AtomicFact
    status: TrackedFactStatus = TrackedFactStatus.ACTIVE
    turn_added: int = Field(ge=0)
    turn_removed: int | None = Field(default=None, ge=0)
    requirement_index: int | None = Field(
        default=None, ge=0,
        description="Which requirement this fact belongs to",
    )
    superseded_by: str | None = Field(default=None, max_length=64)
