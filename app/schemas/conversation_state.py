"""Session-state schema for the multi-turn conversation agent.

Every completed agent turn persists a ``ConversationState`` so the next turn
can recover the previous analysis context without the client re-sending it.
The frontend may still send a lossy ``analysis_summary`` for backward
compatibility, but the authoritative state lives server-side.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import AnyHttpUrl, Field

from app.constants import MAX_REQUIREMENT_CHARS, MAX_REQUIREMENTS
from app.schemas.atomic_fact import CoverageReport, TrackedFact
from app.schemas.domain import AgentAction, StrictModel


class ExtractedRequirement(StrictModel):
    """A single requirement that was extracted and normalized by the pipeline."""

    index: int = Field(
        ge=0,
        le=MAX_REQUIREMENTS - 1,
        description="Position in the original requirements list",
    )
    original_text: str = Field(min_length=1, max_length=MAX_REQUIREMENT_CHARS)
    normalized_text: str | None = Field(default=None, max_length=MAX_REQUIREMENT_CHARS)
    draft_id: str | None = Field(default=None, max_length=128)


class AnalysisResultSummary(StrictModel):
    """Key analysis results saved for context recovery, not the full response."""

    final_status: str = Field(min_length=1, max_length=64)
    requirement_count: int = Field(ge=0, le=50)
    relation_count: int = Field(ge=0)
    issue_count: int = Field(ge=0)
    suggestion_count: int = Field(ge=0)
    top_suggestions: list[str] = Field(default_factory=list, max_length=5)
    requires_human_confirmation: bool = False
    error_code: str | None = Field(default=None, max_length=128)


class EvidenceSummary(StrictModel):
    """Digest of policy evidence retrieved during the last analysis."""

    status: str = Field(default="none", max_length=32)
    hit_count: int = Field(default=0, ge=0)
    top_titles: list[str] = Field(default_factory=list, max_length=10)
    jurisdiction_ids: list[str] = Field(default_factory=list, max_length=10)


class PersistedPolicyEvidence(StrictModel):
    """Adopted search evidence shared by answer, UI and delivery export."""

    evidence_id: str | None = Field(default=None, max_length=128)
    document_id: str = Field(min_length=1, max_length=128)
    policy_id: str | None = Field(default=None, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    issuer: str | None = Field(default=None, max_length=256)
    document_number: str | None = Field(default=None, max_length=128)
    jurisdiction: str | None = Field(default=None, max_length=128)
    locator: str | None = Field(default=None, max_length=256)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    source_url: AnyHttpUrl | None = None
    evidence_summary: str = Field(default="", max_length=2000)
    support_status: str = Field(default="unverifiable", max_length=32)


class ConversationState(StrictModel):
    """Server-side session state for a multi-turn agent conversation.

    Persisted after every completed turn. Restored automatically when the
    client sends only ``conversation_id`` + ``message`` on follow-up turns.
    """

    conversation_id: str = Field(min_length=1, max_length=128)
    turn_index: int = Field(ge=0, description="0-based turn counter")
    last_action: AgentAction
    original_message: str = Field(min_length=1, max_length=4000)

    # Structured requirements extracted by the pipeline
    requirements: list[ExtractedRequirement] = Field(
        default_factory=list, max_length=MAX_REQUIREMENTS
    )

    # F2.9.3: atomic facts tracked across turns for multi-turn delta operations
    facts: list[TrackedFact] = Field(default_factory=list, max_length=100)

    # F2.9.3: post-extraction fidelity audit from the most recent turn
    last_coverage_report: CoverageReport | None = None

    # Analysis result digest (not the full HybridConflictAnalysisResponse)
    analysis_summary: AnalysisResultSummary | None = None

    # Evidence digest
    evidence: EvidenceSummary | None = None

    # Exact documents adopted by an explicit policy-search turn. Unlike the
    # digest above these objects retain stable identity and source metadata.
    adopted_policy_evidence: list[PersistedPolicyEvidence] = Field(
        default_factory=list, max_length=20
    )

    # Text summary for backward compatibility (sent when frontend doesn't
    # have structured state to offer)
    legacy_summary_text: str | None = Field(default=None, max_length=4000)

    # Pending questions that the agent flagged for human review
    pending_questions: list[str] = Field(default_factory=list, max_length=10)

    # Primary jurisdiction resolved from conversation context (e.g. "jinan").
    # Persisted so follow-up turns that omit location hints still resolve
    # the correct jurisdiction for policy retrieval.
    primary_jurisdiction: str | None = Field(default=None, max_length=64)

    # Snapshot of the most recent analysis result for export rendering.
    # Stored as a dict so Word/Excel exporters can render reports without
    # re-running the pipeline or calling any model provider.
    last_analysis_snapshot: dict[str, Any] | None = None

    # Per-turn analysis snapshot history, ordered oldest → newest.
    # ``analysis_snapshots[0]`` is the INITIAL analysis, ``[-1]`` the FINAL.
    # Restores the INITIAL → UPDATE1 → UPDATE2 → FINAL arc for the delivery
    # export without re-reading the conversation or calling any model.
    # Legacy states (persisted before this field existed) fall back to a
    # single-snapshot history derived from ``last_analysis_snapshot``.
    analysis_snapshots: list[dict[str, Any]] = Field(default_factory=list, max_length=50)

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    updated_at: datetime = Field(default_factory=lambda: datetime.now())

    def to_analysis_summary_text(self) -> str:
        """Produce a human-readable summary string for planner prompts."""
        parts: list[str] = []
        if self.analysis_summary:
            a = self.analysis_summary
            parts.append(
                f"状态={a.final_status}；需求 {a.requirement_count} 条；"
                f"关系 {a.relation_count} 项；待确认问题 {a.issue_count} 项"
            )
            if a.top_suggestions:
                parts.append("协调建议：" + "；".join(a.top_suggestions[:3]))
        if self.evidence and self.evidence.hit_count > 0:
            parts.append(f"政策证据命中 {self.evidence.hit_count} 条")
        if self.pending_questions:
            parts.append(f"待处理问题 {len(self.pending_questions)} 项")
        return "。".join(parts) if parts else "暂无分析摘要。"
