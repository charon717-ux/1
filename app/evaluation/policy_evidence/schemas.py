"""Evaluation schemas for the Phase 4A policy-evidence trust chain.

These models are the *public contract* of the four-strategy policy-evidence
evaluation harness.  They are deliberately separate from the phase-3 semantic
evaluation and from the internal hybrid-workflow models.

Design rules (mirror the rest of the project):

* ``extra="forbid"`` everywhere -- an unexpected field is a hard error, never a
  silent ignore.
* The dataset carries a *self-contained synthetic knowledge corpus* and the
  policy-version metadata that a fake version provider resolves.  No real
  database, no network and no model are required to run the harness offline.
* The 24 case types enumerate the trust-chain situations the deterministic
  review (``review_policy_evidence`` + ``build_evidence_reference_v2``) and the
  applicability service must handle: the positive applicable case, every
  rejection category, the retrieval-only situations, the filter variants and the
  hybrid-integration situations.
* The per-case evaluation result preserves the whole prediction (never only an
  aggregate) and never contains a full system prompt, API key, raw policy text
  or hidden model reasoning.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.policy_evidence import PolicyVersion
from app.schemas.requirement_analysis import AnalysisModel


class Split(StrEnum):
    DEV = "dev"
    HOLDOUT = "holdout"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class CaseType(StrEnum):
    """The 24 policy-evidence trust-chain situations covered by the dataset."""

    # --- positive + supported ------------------------------------------------ #
    APPLICABLE_SUPPORTED = "applicable_supported"
    APPLICABLE_LOW_SCORE_UNSUPPORTED = "applicable_low_score_unsupported"
    NATIONAL_SCOPE_APPLIES = "national_scope_applies"
    PAGE_LOCATOR_SINGLE_PAGE = "page_locator_single_page"
    # --- rejection categories (deterministic review) ------------------------ #
    NO_PAGE_LOCATOR = "no_page_locator"
    WRONG_REGION = "wrong_region_jurisdiction_mismatch"
    WRONG_TIME = "wrong_time_future_effective"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"
    REPEALED = "repealed"
    MISSING_METADATA = "missing_metadata"
    UNCERTAIN_APPLICABILITY = "uncertain_applicability"
    # --- retrieval-only situations ------------------------------------------- #
    RETRIEVAL_NONE = "retrieval_none"
    RETRIEVAL_INSUFFICIENT = "retrieval_insufficient"
    MIXED_APPLICABLE_AND_REJECTED = "mixed_applicable_and_rejected"
    # --- filter variants ----------------------------------------------------- #
    VERSION_ID_FILTER = "version_id_filter"
    EXCLUDE_STATUSES_FILTER = "exclude_statuses_filter"
    KNOWLEDGE_LINK_RESOLVED = "knowledge_link_resolved"
    MULTIPLE_APPLICABLE_EVIDENCE = "multiple_applicable_evidence"
    # --- hybrid-integration situations --------------------------------------- #
    POTENTIAL_CONFLICT_NO_APPLICABLE_EVIDENCE = "potential_conflict_no_applicable_evidence"
    POTENTIAL_CONFLICT_WITH_APPLICABLE_EVIDENCE = "potential_conflict_with_applicable_evidence"
    HYBRID_INTEGRATION_SMOKE = "hybrid_integration_smoke"
    HYBRID_RETRIEVAL_NONE = "hybrid_retrieval_none"
    HYBRID_KNOWLEDGE_LINK_UNRESOLVED = "hybrid_knowledge_link_unresolved"


# --------------------------------------------------------------------------- #
# dataset: query + synthetic corpus + policy versions
# --------------------------------------------------------------------------- #
class EvalQuery(AnalysisModel):
    """The retrieval query the case drives through the policy-evidence tool."""

    jurisdiction_id: str = Field(min_length=1, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1, max_length=2000)
    effective_at: date
    top_k: int = Field(default=5, ge=1, le=20)
    version_id: str | None = Field(default=None, max_length=128)
    exclude_statuses: list[str] | None = Field(default=None)


class EvalCorpusChunk(AnalysisModel):
    """One synthetic knowledge chunk used to seed the fake retriever.

    ``retrieval_jurisdiction`` is the *coarse* region used by the retrieval
    filter (a national chunk ``CN`` passes for any ``CN-*`` query, while a
    province chunk only passes for its own province).  The finer policy-version
    jurisdiction is what the applicability layer later judges.  This gap is
    exactly why a document can pass retrieval yet be rejected at the
    applicability layer (``wrong_region``).
    """

    document_id: str = Field(min_length=32, max_length=32)  # 32-char UUID hex
    chunk_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2000)
    page_start: int | None = Field(default=None, ge=1)
    final_score: float = Field(default=0.0, ge=0.0, le=1.0)
    retrieval_jurisdiction: str = Field(min_length=1, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    data_classification: str = "public"
    permission_tags: list[str] = Field(default_factory=lambda: ["public"])
    source_document_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    quoted_summary: str = Field(min_length=1, max_length=500)
    supports_claim: str = Field(min_length=1, max_length=500)


# --------------------------------------------------------------------------- #
# dataset: expected outcomes
# --------------------------------------------------------------------------- #
class ExpectedApplicabilityOutcome(AnalysisModel):
    """Expected retrieval outcome for one provider configuration."""

    policy_evidence_count: int = 0
    has_applicable_evidence: bool = False
    applicability_summary: dict[str, int] | None = None
    rejection_reasons: list[str] | None = None


class EvalExpectedRetrieval(AnalysisModel):
    status: Literal["found", "insufficient", "none"] | None = None
    hit_count: int | None = None
    # When the version provider is NOT injected the tool returns no V2 refs.
    without_provider: ExpectedApplicabilityOutcome = Field(
        default_factory=lambda: ExpectedApplicabilityOutcome()
    )
    # When the version provider IS injected the tool enriches each hit with a
    # page/version-aware V2 reference and a deterministic applicability verdict.
    with_provider: ExpectedApplicabilityOutcome | None = None


class PolicyEvidenceEvaluationCase(AnalysisModel):
    case_id: str = Field(min_length=1, max_length=128)
    split: Split
    case_type: CaseType
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=4000)
    source_type: str = "synthetic_public_workflow"
    query: EvalQuery
    corpus: list[EvalCorpusChunk] = Field(min_length=1)
    policy_versions: dict[str, PolicyVersion | None] = Field(default_factory=dict)
    expected: EvalExpectedRetrieval
    expected_hybrid_final_status: list[str] = Field(
        default_factory=lambda: ["completed", "needs_more_information"]
    )
    tags: list[str] = Field(default_factory=list)
    difficulty: Difficulty = Difficulty.MEDIUM
    notes: str | None = None

    @model_validator(mode="after")
    def check_source_type(self) -> PolicyEvidenceEvaluationCase:
        if self.source_type != "synthetic_public_workflow":
            raise ValueError("source_type must be 'synthetic_public_workflow'")
        # Every corpus document should have a corresponding version entry so the
        # dataset is self-consistent (a missing key is allowed only when the
        # case deliberately tests an unresolved knowledge link).
        return self


class PolicyEvidenceEvaluationDataset(AnalysisModel):
    version: str = Field(min_length=1, max_length=64)
    split: Split
    source_type: str = "synthetic_public_workflow"
    created_at: datetime
    cases: list[PolicyEvidenceEvaluationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def check_consistency(self) -> PolicyEvidenceEvaluationDataset:
        if self.source_type != "synthetic_public_workflow":
            raise ValueError("source_type must be 'synthetic_public_workflow'")
        case_ids = [case.case_id for case in self.cases]
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("case_id must be unique within a dataset file")
        for case in self.cases:
            if case.split != self.split:
                raise ValueError(
                    f"case {case.case_id} split {case.split} does not match file split {self.split}"
                )
        return self


# --------------------------------------------------------------------------- #
# unified per-case evaluation result
# --------------------------------------------------------------------------- #
class PolicyEvidenceStrategyResult(AnalysisModel):
    strategy: str = Field(min_length=1, max_length=64)
    case_id: str = Field(min_length=1, max_length=128)
    case_type: str = Field(min_length=1, max_length=64)
    query_jurisdiction_id: str = Field(min_length=1, max_length=128)
    # retrieval-strategy outputs
    status: str | None = None
    hit_count: int = 0
    policy_evidence_count: int = 0
    has_applicable_evidence: bool = False
    applicability_summary: dict[str, int] = Field(default_factory=dict)
    rejection_reasons: list[str] = Field(default_factory=list)
    # hybrid-strategy outputs
    tool_registered: bool = False
    evidence_review_present: bool = False
    final_status: str | None = None
    # shared
    notes: list[str] = Field(default_factory=list)
    error_code: str | None = None
    simulated: bool = False


# --------------------------------------------------------------------------- #
# error cases + metrics + report
# --------------------------------------------------------------------------- #
class PolicyEvidenceErrorCase(AnalysisModel):
    strategy: str
    case_id: str
    case_type: str
    error_type: str
    detail: str = Field(min_length=1, max_length=2000)
    expected: object = None
    predicted: object = None


class PolicyEvidenceCaseMatch(AnalysisModel):
    strategy: str
    case_id: str
    case_type: str
    status_match: bool = False
    hit_count_match: bool = False
    policy_evidence_count_match: bool = False
    has_applicable_evidence_match: bool = False
    applicability_summary_match: bool = False
    rejection_reasons_match: bool = False
    final_status_match: bool = False
    tool_registered_match: bool = False
    evidence_review_present_match: bool = False
    any_error: bool = False


class PolicyEvidenceStrategyMetrics(AnalysisModel):
    retrieval: dict[str, float] = Field(default_factory=dict)
    applicability: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, float] = Field(default_factory=dict)
    hybrid: dict[str, float] = Field(default_factory=dict)
    safety: dict[str, float] = Field(default_factory=dict)
    efficiency: dict[str, float] = Field(default_factory=dict)


class PolicyEvidenceRunManifest(AnalysisModel):
    run_id: str = Field(min_length=1, max_length=128)
    started_at: datetime
    finished_at: datetime | None = None
    dataset_path: str
    dataset_split: str
    dataset_sha256: str
    frozen_holdout_sha256: str | None = None
    strategies: list[str]
    provider: str
    model: str
    simulated: bool = True
    total_cases: int
    success_cases: list[str] = Field(default_factory=list)
    failed_cases: list[str] = Field(default_factory=list)
    skipped_cases: list[str] = Field(default_factory=list)


class PolicyEvidenceEvaluationReport(AnalysisModel):
    run_id: str = Field(min_length=1, max_length=128)
    dataset_version: str
    dataset_split: str
    dataset_sha256: str
    is_simulation: bool
    provider: str
    model: str
    generated_at: datetime
    honesty_status: str = "engineering_complete_real_policy_evaluation_pending"
    strategies: list[str]
    case_results: list[PolicyEvidenceStrategyResult] = Field(default_factory=list)
    case_matches: list[PolicyEvidenceCaseMatch] = Field(default_factory=list)
    metrics: dict[str, PolicyEvidenceStrategyMetrics] = Field(default_factory=dict)
    error_cases: list[PolicyEvidenceErrorCase] = Field(default_factory=list)
    manifest: PolicyEvidenceRunManifest
