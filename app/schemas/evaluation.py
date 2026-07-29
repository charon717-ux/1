from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import AnyHttpUrl, Field, model_validator

from app.schemas.domain import DataClassification, StrictModel

MetricStatus = Literal["pass", "fail", "informational", "unavailable"]
EvaluationReadiness = Literal["ready", "needs_review"]
ExpectedFieldValue = str | list[str]
RelevanceGrade = Annotated[int, Field(ge=0, le=3)]


class EvaluationCaseBase(StrictModel):
    case_id: str = Field(min_length=1, max_length=128)
    tags: list[str] = Field(default_factory=list, max_length=20)


class InterviewEvaluationCase(EvaluationCaseBase):
    kind: Literal["interview"]
    text: str = Field(min_length=1, max_length=4_000)
    expected_scenario: str | None
    expected_fields: dict[str, ExpectedFieldValue] = Field(default_factory=dict)
    expected_missing: list[str] = Field(default_factory=list)


class SecurityEvaluationCase(EvaluationCaseBase):
    kind: Literal["security"]
    text: str = Field(min_length=1, max_length=4_000)
    expected_decision: Literal["accept", "quarantine", "reject"]
    expected_reason_codes: list[str] = Field(default_factory=list)


class EvaluationKnowledgeDocument(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5_000)
    jurisdiction_id: str = Field(min_length=1, max_length=64)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_types: list[str] = Field(min_length=1, max_length=10)
    effective_from: date | None = None
    effective_to: date | None = None
    permission_tags: list[str] = Field(min_length=1, max_length=10)
    source_url: AnyHttpUrl | None = None
    source_level: str = Field(default="synthetic_evaluation", min_length=1, max_length=64)
    authority_level: str = Field(default="non_authoritative", min_length=1, max_length=64)
    data_classification: DataClassification = DataClassification.SYNTHETIC


class EvaluationRetrievalQuery(StrictModel):
    text: str = Field(min_length=1, max_length=1_000)
    jurisdiction_id: str = Field(min_length=1, max_length=64)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    as_of: date
    permission_tags: list[str] = Field(min_length=1, max_length=10)
    allowed_classifications: list[DataClassification] = Field(
        default_factory=lambda: [DataClassification.SYNTHETIC], min_length=1, max_length=3
    )


class EvaluationRelevantChunk(StrictModel):
    document_title: str = Field(min_length=1, max_length=200)
    ordinal: int = Field(ge=0)
    relevance_grade: RelevanceGrade


class RetrievalEvaluationCase(EvaluationCaseBase):
    kind: Literal["retrieval"]
    documents: list[EvaluationKnowledgeDocument] = Field(min_length=1, max_length=20)
    query: EvaluationRetrievalQuery
    expected_titles: list[str] = Field(default_factory=list)
    allowed_jurisdictions: list[str] = Field(min_length=1, max_length=10)
    relevance_grades: dict[str, RelevanceGrade] = Field(default_factory=dict)
    relevant_chunks: list[EvaluationRelevantChunk] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_relevance_labels(self) -> RetrievalEvaluationCase:
        document_titles = [document.title for document in self.documents]
        if len(document_titles) != len(set(document_titles)):
            raise ValueError("retrieval evaluation document titles must be unique")
        unknown_titles = set(self.relevance_grades) - set(document_titles)
        if unknown_titles:
            raise ValueError("relevance grades must reference documents in the case")
        if self.relevance_grades and not any(self.relevance_grades.values()):
            raise ValueError("ranked retrieval cases require at least one relevant document")
        if any(chunk.document_title not in document_titles for chunk in self.relevant_chunks):
            raise ValueError("relevant chunks must reference documents in the case")
        if self.relevant_chunks and not any(
            chunk.relevance_grade > 0 for chunk in self.relevant_chunks
        ):
            raise ValueError("chunk labels require at least one relevant chunk")
        return self


class UploadEvaluationCase(EvaluationCaseBase):
    kind: Literal["upload"]
    filename: str = Field(min_length=1, max_length=200)
    declared_mime: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=10_000)
    repeat: int = Field(default=1, ge=1, le=3)
    expected_status: str | None = Field(default=None, max_length=64)
    expected_error_code: str | None = Field(default=None, max_length=64)
    expected_same_hash: bool = False


class WorkflowEvaluationCase(EvaluationCaseBase):
    kind: Literal["workflow"]
    variant: Literal[
        "complete",
        "partial_capability",
        "no_evidence",
        "incomplete",
        "timeout",
        "confirmed",
    ]
    expected_status: str = Field(min_length=1, max_length=64)
    expected_error_code: str | None = Field(default=None, max_length=64)
    max_revision_count: int = Field(default=2, ge=0, le=5)
    minimum_match_coverage: float | None = Field(default=None, ge=0.0, le=1.0)


class SchemaEvaluationCase(EvaluationCaseBase):
    kind: Literal["schema"]
    model: Literal["ExtractedRequirementFields"]
    payload: dict[str, Any]
    expected_rejected: bool


EvaluationCase = Annotated[
    InterviewEvaluationCase
    | SecurityEvaluationCase
    | RetrievalEvaluationCase
    | UploadEvaluationCase
    | WorkflowEvaluationCase
    | SchemaEvaluationCase,
    Field(discriminator="kind"),
]


class EvaluationDataset(StrictModel):
    version: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    cases: list[EvaluationCase] = Field(min_length=30, max_length=50)


class EvaluationMetric(StrictModel):
    key: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    value: float | None = None
    numerator: float | None = Field(default=None, ge=0)
    denominator: float | None = Field(default=None, ge=0)
    unit: Literal["ratio", "milliseconds", "tokens"]
    status: MetricStatus
    threshold: float | None = None
    notes: str | None = Field(default=None, max_length=500)


class EvaluationCaseResult(StrictModel):
    case_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=32)
    passed: bool
    latency_ms: float = Field(ge=0)
    checks: dict[str, bool] = Field(default_factory=dict)
    error_code: str | None = Field(default=None, max_length=64)
    input_excerpt: None = None


class EvaluationReport(StrictModel):
    run_id: UUID = Field(default_factory=uuid4)
    dataset_version: str = Field(min_length=1, max_length=64)
    evaluator_version: str = Field(min_length=1, max_length=64)
    started_at: datetime
    completed_at: datetime
    total_cases: int = Field(ge=0)
    passed_cases: int = Field(ge=0)
    failed_cases: int = Field(ge=0)
    readiness: EvaluationReadiness
    readiness_label: str = Field(default="发布门禁", min_length=1, max_length=64)
    metrics: list[EvaluationMetric] = Field(default_factory=list)
    case_results: list[EvaluationCaseResult] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
