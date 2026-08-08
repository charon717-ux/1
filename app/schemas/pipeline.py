"""API-boundary schemas for ``POST /api/pipeline/run`` (P2-6A one-shot pipeline).

The pipeline endpoint turns free-text natural-language requirements into a
ready-to-export conflict analysis in a single call:

* ``requirements`` — 1..5 natural-language requirement descriptions; each is
  single-shot extracted by the interview subsystem into a structured draft
  (no clarifying Q&A rounds — gaps are flagged, not interrogated);
* the analysis step reuses the hybrid conflict analysis service, so a single
  requirement degrades honestly to a completeness check (the API never claims a
  cross-department analysis for one item) and policy evidence only surfaces
  with two or more requirements;
* the response embeds the full interview sessions (extracted drafts) plus the
  redacted analysis, so the frontend renders the "一条龙" chat and the existing
  analysis panels from one request.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.domain import DataClassification, StrictModel
from app.schemas.hybrid_api import HybridConflictAnalysisResponse
from app.schemas.interviews import InterviewSession

PIPELINE_MAX_REQUIREMENTS = 5
PIPELINE_MAX_REQUIREMENT_CHARS = 4000


class RequirementPipelineRequest(StrictModel):
    requirements: list[str] = Field(min_length=1, max_length=PIPELINE_MAX_REQUIREMENTS)
    enable_semantic_analysis: bool = False
    enable_policy_evidence: bool = True
    require_human_confirmation: bool = True
    data_classification: DataClassification = DataClassification.INTERNAL_DEMO

    @field_validator("requirements")
    @classmethod
    def normalize_requirements(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            stripped = raw.strip()
            if not stripped:
                raise ValueError("requirement text must not be blank")
            if len(stripped) > PIPELINE_MAX_REQUIREMENT_CHARS:
                raise ValueError(
                    f"requirement text must not exceed {PIPELINE_MAX_REQUIREMENT_CHARS} characters"
                )
            cleaned.append(stripped)
        return cleaned


class RequirementPipelineResponse(StrictModel):
    pipeline_id: str = Field(min_length=1, max_length=64)
    created_at: datetime
    requirements: list[str] = Field(default_factory=list)
    draft_ids: list[str] = Field(default_factory=list)
    sessions: list[InterviewSession] = Field(default_factory=list)
    analysis: HybridConflictAnalysisResponse
    notes: list[str] = Field(default_factory=list)
    # P2-6B: whether the run actually used the runtime web search tool (looked up
    # via the agent tool trace). Always false when web search was not registered.
    web_search_used: bool = False
