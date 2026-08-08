"""Report export request schema (P1-2).

The frontend posts the analysis result it already holds (relations, issues,
coordination suggestions, policy evidence, notes) plus the requirement ids.
The backend resolves requirement texts from its repository and renders a Word
or Excel report. Pure deterministic rendering -- no model call, nothing
invented; unknown metadata stays blank or is flagged for human review.
"""

from __future__ import annotations

from pydantic import Field

from app.schemas.domain import StrictModel


class ReportRelation(StrictModel):
    relation_type: str = Field(min_length=1)
    requirement_ids: list[str] = Field(min_length=2, max_length=2)
    explanation: str = Field(default="")
    severity: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    judgment_source: str | None = None
    evidence_values: list[str] = Field(default_factory=list)
    requires_human_review: bool = False


class ReportIssue(StrictModel):
    relation_type: str = Field(min_length=1)
    requirement_id: str = Field(min_length=1)
    explanation: str = Field(default="")
    severity: str | None = None
    requires_human_review: bool = False


class ReportSuggestion(StrictModel):
    suggestion_type: str = Field(default="")
    suggested_action: str = Field(default="")
    responsible_parties: list[str] = Field(default_factory=list)


class ReportEvidence(StrictModel):
    evidence_id: str = Field(min_length=1)
    title: str = Field(default="")
    document_number: str | None = None
    excerpt: str | None = None
    source_url: str | None = None
    effective_from: str | None = None
    policy_status: str | None = None
    applicability_status: str | None = None
    applicability_reasons: list[str] = Field(default_factory=list)
    locator: str | None = None
    requires_human_review: bool = False


class ReportEvidenceReview(StrictModel):
    applicable: int = Field(default=0, ge=0)
    uncertain: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)


class ReportExportRequest(StrictModel):
    analysis_id: str = Field(min_length=1)
    analyzed_at: str = Field(min_length=1)
    final_status: str = Field(min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    notes: list[str] | None = None
    engine_versions: dict[str, str] | None = None
    relations: list[ReportRelation] = Field(default_factory=list)
    issues: list[ReportIssue] = Field(default_factory=list)
    coordination_suggestions: list[ReportSuggestion] = Field(default_factory=list)
    policy_evidence: list[ReportEvidence] = Field(default_factory=list)
    evidence_review: ReportEvidenceReview | None = None
