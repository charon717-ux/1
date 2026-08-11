from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Generic, Literal, Self, TypeVar
from uuid import UUID, uuid4

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Shared agent-chat types (avoid circular imports between agent_chat.py and
# conversation_state.py).
# ---------------------------------------------------------------------------
AgentAction = Literal[
    "analyze",
    "reanalyze",
    "answer",
    "search_policy",
    "search_web",
    "clarify",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceType(StrEnum):
    CHAT = "chat"
    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"
    MARKDOWN = "md"
    TEXT = "txt"


class ProvenanceType(StrEnum):
    USER_PROVIDED = "user_provided"
    DOCUMENT_EXTRACTED = "document_extracted"
    AGENT_INFERRED = "agent_inferred"
    PENDING_CONFIRMATION = "pending_confirmation"


class DataClassification(StrEnum):
    PUBLIC = "public"
    SYNTHETIC = "synthetic"
    INTERNAL_DEMO = "internal_demo"
    RESTRICTED = "restricted"


class ProcessingStatus(StrEnum):
    DRAFT = "draft"
    NEEDS_CLARIFICATION = "needs_clarification"
    READY_FOR_ANALYSIS = "ready_for_analysis"
    PROCESSING = "processing"
    REVIEW_PENDING = "review_pending"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


class HumanReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_USER = "waiting_for_user"
    WAITING_FOR_HUMAN = "waiting_for_human"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentStepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


T = TypeVar("T")


class TraceableValue(StrictModel, Generic[T]):
    """A domain value with explicit origin and confirmation metadata."""

    value: T
    provenance: ProvenanceType
    source_ref: str | None = Field(default=None, min_length=1, max_length=256)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confirmed: bool = False

    @model_validator(mode="after")
    def validate_provenance_metadata(self) -> Self:
        if self.provenance is ProvenanceType.DOCUMENT_EXTRACTED and not self.source_ref:
            raise ValueError("source_ref is required for document-extracted values")
        if self.provenance is ProvenanceType.AGENT_INFERRED and self.confidence is None:
            raise ValueError("confidence is required for agent-inferred values")
        if self.provenance is ProvenanceType.PENDING_CONFIRMATION and self.confirmed:
            raise ValueError("confirmed must be false for pending-confirmation values")
        return self


class EvidenceReference(StrictModel):
    document_id: UUID
    chunk_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    source_url: AnyHttpUrl | None = None
    quoted_summary: str = Field(min_length=1, max_length=500)
    supports_claim: str = Field(min_length=1, max_length=500)
    effective_at: datetime | None = None
    jurisdiction_id: str = Field(min_length=1, max_length=128)


class RequirementDraft(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    title: TraceableValue[str]
    source_type: SourceType
    department_alias: TraceableValue[str]
    jurisdiction_id: TraceableValue[str]
    scenario_type: TraceableValue[str]
    business_problem: TraceableValue[str]
    objectives: list[TraceableValue[str]] = Field(default_factory=list)
    task_objects: list[TraceableValue[str]] = Field(default_factory=list)
    area_description: TraceableValue[str] | None = None
    frequency: TraceableValue[str] | None = None
    timeliness_requirement: TraceableValue[str] | None = None
    expected_outputs: list[TraceableValue[str]] = Field(default_factory=list)
    existing_resources: list[TraceableValue[str]] = Field(default_factory=list)
    required_capabilities: list[TraceableValue[str]] = Field(default_factory=list)
    required_data: list[TraceableValue[str]] = Field(default_factory=list)
    required_integrations: list[TraceableValue[str]] = Field(default_factory=list)
    stakeholders: list[TraceableValue[str]] = Field(default_factory=list)
    constraints: list[TraceableValue[str]] = Field(default_factory=list)
    expected_benefits: list[TraceableValue[str]] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    deferred_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    assumptions: list[TraceableValue[str]] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    data_classification: DataClassification
    processing_status: ProcessingStatus = ProcessingStatus.DRAFT
    human_review_status: HumanReviewStatus = HumanReviewStatus.PENDING
    workflow_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_timestamps(self) -> Self:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        return self


class KnowledgeDocument(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=200)
    document_type: str = Field(min_length=1, max_length=64)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_types: list[str] = Field(default_factory=list)
    effective_from: date | None = None
    effective_to: date | None = None
    source_url: AnyHttpUrl | None = None
    source_level: str = Field(min_length=1, max_length=64)
    authority_level: str = Field(min_length=1, max_length=64)
    data_classification: DataClassification
    version: str = Field(min_length=1, max_length=64)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_effective_dates(self) -> Self:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not be earlier than effective_from")
        return self


class CapabilityProfile(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    provider_alias: str = Field(min_length=1, max_length=200)
    capability_types: list[str] = Field(default_factory=list)
    supported_scenarios: list[str] = Field(default_factory=list)
    supported_regions: list[str] = Field(default_factory=list)
    equipment_capabilities: list[str] = Field(default_factory=list)
    data_capabilities: list[str] = Field(default_factory=list)
    platform_capabilities: list[str] = Field(default_factory=list)
    operation_capabilities: list[str] = Field(default_factory=list)
    public_qualifications: list[str] = Field(default_factory=list)
    public_cases: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    is_synthetic: bool


class ScenarioTemplate(StrictModel):
    scenario_type: str = Field(min_length=1, max_length=128)
    required_fields: list[str] = Field(min_length=1)
    optional_fields: list[str] = Field(default_factory=list)
    recommended_questions: list[str] = Field(default_factory=list)
    typical_stakeholders: list[str] = Field(default_factory=list)
    typical_outputs: list[str] = Field(default_factory=list)
    required_evidence_types: list[str] = Field(default_factory=list)
    forbidden_assumptions: list[str] = Field(default_factory=list)
    version: str = Field(min_length=1, max_length=32)


class AgentRun(StrictModel):
    run_id: UUID = Field(default_factory=uuid4)
    requirement_id: UUID
    workflow_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    status: RunStatus
    error_code: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AgentStep(StrictModel):
    step_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    requirement_id: UUID | None = None
    step_name: str = Field(min_length=1, max_length=128)
    agent_name: str | None = Field(default=None, max_length=128)
    status: AgentStepStatus
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    input_summary: str | None = Field(default=None, max_length=2000)
    output_summary: str | None = Field(default=None, max_length=2000)
    model_name: str | None = Field(default=None, max_length=128)
    prompt_version: str | None = Field(default=None, max_length=64)
    latency_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    retry_count: int = Field(default=0, ge=0)
    error_code: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=utc_now)
