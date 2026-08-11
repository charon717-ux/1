"""API-boundary schemas for ``POST /api/requirement-relations/analyze-hybrid``.

These models are the *public contract* of the hybrid conflict analysis API and
are deliberately separate from the internal workflow models
(:mod:`app.schemas.semantic_conflict` / :mod:`app.schemas.hybrid_conflict`):

* the request never carries provider names, API keys or prompt text;
* client budgets can only *shrink* the server-side caps (schema-enforced
  ranges: ``max_llm_calls`` 0-3, ``max_tool_calls`` 0-6);
* duplicate requirement ids are a stable validation error, never a silent
  dedup;
* the response is a redacted, truthful projection of the workflow result —
  no full prompts, no API keys, no raw policy documents, no unsafe input;
* ``final_status`` (business state) stays strictly separated from
  ``error_code`` (machine-readable failure reason). A non-empty ``error_code``
  is required when ``final_status`` is ``failed``, forbidden when ``completed``,
  and optional-but-known on the holding/degradation states
  (``waiting_for_human`` / ``needs_more_information`` / ``manual_intervention_required``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Self

from pydantic import Field, field_validator, model_validator

from app.schemas.hybrid_conflict import HybridWorkflowErrorCode, NodeTrace
from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.semantic_conflict import (
    CoordinationSuggestion,
    EvidenceReviewResult,
    FinalStatus,
    RequirementPair,
    SemanticConflictDecision,
    ToolExecutionRecord,
)

#: Server-side hard caps — the client may only shrink these, never raise them.
SERVER_MAX_LLM_CALLS = 3
SERVER_MAX_TOOL_CALLS = 6
SERVER_MAX_WORKFLOW_STEPS = 8
SERVER_MAX_REVISION_COUNT = 1

#: Every value the central workflow error-code enum can take. Used to reject
#: arbitrary / generic reason strings on non-failed responses.
_KNOWN_WORKFLOW_ERROR_CODES = frozenset(code.value for code in HybridWorkflowErrorCode)


class HybridConflictAnalysisRequest(AnalysisModel):
    """Request body of the hybrid conflict analysis API.

    Notes:
    * ids are stripped; blank or duplicate ids are rejected (stable 422);
    * a single requirement is accepted, but then only the completeness check
      runs — the API never claims a cross-department analysis for one item;
    * ``None`` budgets mean "use the server default"; explicit values are
      capped by schema ranges so they can only shrink the server budget;
    * ``enable_semantic_analysis=False`` forces the effective LLM budget to 0.
    """

    requirement_ids: list[str] = Field(min_length=1, max_length=50)
    enable_semantic_analysis: bool = False
    enable_policy_evidence: bool = False
    require_human_confirmation: bool = True
    max_llm_calls: int | None = Field(default=None, ge=0, le=SERVER_MAX_LLM_CALLS)
    max_tool_calls: int | None = Field(default=None, ge=0, le=SERVER_MAX_TOOL_CALLS)
    max_workflow_steps: int | None = Field(default=None, ge=1, le=SERVER_MAX_WORKFLOW_STEPS)
    include_information_gaps: bool = True

    @field_validator("requirement_ids")
    @classmethod
    def normalize_requirement_ids(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            stripped = raw.strip()
            if not stripped:
                raise ValueError("requirement id must not be blank")
            if len(stripped) > 128:
                raise ValueError("requirement id must not exceed 128 characters")
            cleaned.append(stripped)
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("duplicate requirement ids are not allowed")
        return cleaned


class HybridAnalysisUsage(AnalysisModel):
    """Truthful resource accounting for one hybrid analysis run.

    Unavailable numbers are ``null`` — the fake provider never fabricates
    token counts or costs, and no cost is invented without a price table.
    """

    workflow_steps_used: int = Field(default=0, ge=0)
    llm_calls_used: int = Field(default=0, ge=0)
    tool_calls_used: int = Field(default=0, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    estimated_cost: float | None = Field(default=None, ge=0.0)
    cost_currency: str | None = Field(default=None, max_length=8)
    cost_is_estimate: bool = False

    @model_validator(mode="after")
    def cost_fields_consistent(self) -> Self:
        if self.estimated_cost is None:
            # Never claim a currency or estimation status without a number.
            self.cost_currency = None
            self.cost_is_estimate = False
        return self


class HybridConflictAnalysisResponse(AnalysisModel):
    """Redacted public response of the hybrid conflict analysis API."""

    analysis_id: str = Field(min_length=1, max_length=128)
    analyzed_at: datetime
    requirement_ids: list[str] = Field(default_factory=list)
    requirement_count: int = Field(ge=0)
    final_status: FinalStatus
    error_code: str | None = Field(default=None, max_length=128)
    requires_human_confirmation: bool = True
    semantic_analysis_enabled: bool = False
    deterministic_result: dict[str, object] = Field(default_factory=dict)
    #: Structured normalized requirements from the deterministic analysis,
    #: including time windows, altitude constraints, spatial scopes, etc.
    normalized_requirements: list[dict[str, object]] = Field(default_factory=list)
    semantic_candidates: list[RequirementPair] = Field(default_factory=list)
    semantic_decisions: list[SemanticConflictDecision] = Field(default_factory=list)
    merged_relations: list[dict[str, object]] = Field(default_factory=list)
    issues: list[dict[str, object]] = Field(default_factory=list)
    dependency_graph: dict[str, object] = Field(default_factory=dict)
    coordination_suggestions: list[CoordinationSuggestion] = Field(default_factory=list)
    evidence_review: EvidenceReviewResult | None = None
    node_traces: list[NodeTrace] = Field(default_factory=list)
    agent_trace: list[ToolExecutionRecord] = Field(default_factory=list)
    revision_count: int = Field(default=0, ge=0)
    usage: HybridAnalysisUsage
    engine_versions: dict[str, str] = Field(default_factory=dict)
    prompt_version: str | None = None
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def error_code_state_consistency(self) -> Self:
        """Reason codes are permitted on non-failed business states.

        * ``COMPLETED`` must carry no ``error_code`` (it succeeded).
        * ``FAILED`` must carry a non-empty ``error_code``.
        * Holding/degradation states (``WAITING_FOR_HUMAN``,
          ``NEEDS_MORE_INFORMATION``, ``MANUAL_INTERVENTION_REQUIRED``) may carry
          a *known* workflow reason code so degraded runs stay debuggable. An
          arbitrary or generic ``UNKNOWN_ERROR`` string is rejected, so callers
          can trust the vocabulary — business reason codes are never rewritten
          into a generic catch-all.
        """

        if self.final_status is FinalStatus.COMPLETED:
            if self.error_code is not None:
                raise ValueError("error_code must be null when final_status is completed")
            return self
        if self.final_status is FinalStatus.FAILED:
            if not self.error_code:
                raise ValueError("error_code must be set when final_status is failed")
            return self
        if self.error_code is not None and self.error_code not in _KNOWN_WORKFLOW_ERROR_CODES:
            raise ValueError(
                "error_code for a non-failed state must be a known workflow reason code"
            )
        return self
