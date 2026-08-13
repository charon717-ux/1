"""AnswerContext — the minimal user-visible fact model for grounded LLM verbalization.

Design rules (F2.8.1):
* All fields use display titles / human-readable names — no UUIDs, no internal IDs.
* No trace_id, embedding score, reranker score, debug data, or raw state dumps.
* Only ACTIVE current business state enters the context; SUPERSEDED/UNSET history
  defaults out unless the user explicitly asks about change history.
* ``preferred``, ``tentative``, ``unresolved`` modality must be preserved.
* Every field is a "fact the model can safely say."
"""

from __future__ import annotations

from pydantic import Field

from app.schemas.domain import StrictModel


class RequirementSummary(StrictModel):
    """A single requirement condensed for safe model consumption."""

    title: str = Field(min_length=1, max_length=200)
    actor: str | None = Field(default=None, max_length=128)
    task_type: str | None = Field(default=None, max_length=128)
    active_constraints: list[str] = Field(default_factory=list, max_length=20)
    #: One of "active" | "modified" | "unset" — never raw internal enums.
    status: str = Field(default="active", max_length=32)
    #: Fields the pipeline flagged as unresolved (human-readable).
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)


class ConflictSummary(StrictModel):
    """A single conflict/dependency relation rendered for the model."""

    left: str = Field(min_length=1, max_length=200)
    right: str = Field(min_length=1, max_length=200)
    relation_type: str = Field(min_length=1, max_length=128)
    severity: str = Field(default="medium", max_length=32)
    #: Explanation sourced from pipeline rule output, NOT re-derived by the LLM.
    reason: str = Field(min_length=1, max_length=2000)
    confidence: str = Field(default="medium", max_length=32)
    confirmed: bool = False


class DependencySummary(StrictModel):
    """A dependency edge between requirements."""

    from_req: str = Field(min_length=1, max_length=200)
    to_req: str = Field(min_length=1, max_length=200)
    dependency_type: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=2000)


class MissingInformation(StrictModel):
    """An information gap flagged by the pipeline."""

    description: str = Field(min_length=1, max_length=1000)
    affected_requirement: str | None = Field(default=None, max_length=200)
    impact: str = Field(default="", max_length=500)


class PolicyEvidenceSummary(StrictModel):
    """A single verified policy-evidence reference, rendered for the model."""

    document_title: str = Field(min_length=1, max_length=512)
    jurisdiction: str = Field(default="", max_length=128)
    locator: str = Field(default="", max_length=256)
    excerpt_summary: str = Field(default="", max_length=500)
    supports: str = Field(default="", max_length=500)


class DimensionComparison(StrictModel):
    """Pairwise operational overlaps, separate from composite relations."""

    time_overlap: bool | None = None
    time_overlap_range: str | None = Field(default=None, max_length=64)
    altitude_overlap: bool | None = None
    altitude_overlap_range: str | None = Field(default=None, max_length=64)
    spatial_overlap: bool | None = None
    spatial_description: str | None = Field(default=None, max_length=500)
    composite_conflict: bool = False
    composite_relation_count: int = Field(default=0, ge=0)


class AnswerContext(StrictModel):
    """The minimal, safe fact set for LLM verbalization.

    Every field is sourced deterministically from the pipeline analysis and
    conversation state — never fabricated, never augmented by the verbalizer.
    """

    current_user_message: str = Field(min_length=1, max_length=4000)

    #: Inferred from the user message — "analysis" | "why" | "follow_up" |
    #: "policy" | "summary" | "recommendation" | "general".
    conversation_intent: str | None = Field(default=None, max_length=64)

    #: Pipeline final_status in human-readable Chinese.
    conclusion_status: str = Field(min_length=1, max_length=64)

    #: Human-readable requirement summaries (only active current state).
    requirement_summaries: list[RequirementSummary] = Field(default_factory=list, max_length=20)

    conflict_summaries: list[ConflictSummary] = Field(default_factory=list, max_length=30)

    dependency_summaries: list[DependencySummary] = Field(default_factory=list, max_length=30)

    missing_information: list[MissingInformation] = Field(default_factory=list, max_length=20)

    policy_evidence: list[PolicyEvidenceSummary] = Field(default_factory=list, max_length=10)

    #: Structured dimensional facts. These may show overlap even when the
    #: frozen conflict taxonomy produces no composite operational relation.
    dimension_comparison: DimensionComparison | None = None

    coordination_suggestions: list[str] = Field(default_factory=list, max_length=10)

    previous_answer_summary: str | None = Field(default=None, max_length=2000)

    #: Transparency counters — the model may reference these to honestly state
    #: "共检出 N 项冲突，以下列出最重要的 M 项".
    total_conflict_count: int = Field(default=0, ge=0)
    total_issue_count: int = Field(default=0, ge=0)
    total_suggestion_count: int = Field(default=0, ge=0)
    total_evidence_count: int = Field(default=0, ge=0)

    #: When non-zero, the context was truncated for token budget.
    omitted_conflict_count: int = Field(default=0, ge=0)
    omitted_issue_count: int = Field(default=0, ge=0)

    #: Whether the deterministic/hybrid conflict analysis had sufficient
    #: structured inputs (time_window, altitude_interval, spatial_scope) and
    #: executed successfully. Independent of policy evidence sufficiency.
    #: - True + conflict_detected=True  → ASSESSED_CONFLICT
    #: - True + conflict_detected=False → ASSESSED_NO_CONFLICT
    #: - False                           → NOT_ASSESSED (e.g. A08 scenario)
    conflict_assessment_possible: bool = True

    #: Whether at least one non-information-gap conflict relation was found.
    #: Only meaningful when conflict_assessment_possible is True.
    conflict_detected: bool = False

    #: Whether the policy evidence retrieval found sufficient, applicable
    #: evidence to support a confident POLICY / COMPLIANCE conclusion.
    #: When False, the verbalizer MUST NOT expand retrieved hits into
    #: definitive policy-compliance claims. Does NOT control deterministic
    #: conflict assessment — those results are captured in
    #: conflict_assessment_possible / conflict_detected.
    policy_evidence_sufficient: bool = True
