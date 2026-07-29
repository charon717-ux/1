from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from app.schemas.domain import (
    AgentStepStatus,
    DataClassification,
    EvidenceReference,
    HumanReviewStatus,
    StrictModel,
)


class WorkflowRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_USER = "waiting_for_user"
    WAITING_FOR_HUMAN = "waiting_for_human"
    MANUAL_INTERVENTION_REQUIRED = "manual_intervention_required"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewDecision(StrEnum):
    APPROVED = "approved"
    REVISE = "revise"


class ObservationStatus(StrEnum):
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class CapabilityMatchWeights(StrictModel):
    scenario: float = Field(default=0.20, ge=0.0, le=1.0)
    region: float = Field(default=0.15, ge=0.0, le=1.0)
    capability: float = Field(default=0.25, ge=0.0, le=1.0)
    case: float = Field(default=0.10, ge=0.0, le=1.0)
    evidence: float = Field(default=0.15, ge=0.0, le=1.0)
    integration: float = Field(default=0.15, ge=0.0, le=1.0)
    conflict_penalty: float = Field(default=0.15, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_positive_weight_total(self) -> Self:
        positive_total = (
            self.scenario
            + self.region
            + self.capability
            + self.case
            + self.evidence
            + self.integration
        )
        if positive_total <= 0:
            raise ValueError("positive capability match weights must sum above zero")
        return self


class RequirementAgentOutput(StrictModel):
    requirement_id: UUID
    is_complete: bool
    missing_fields: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    required_data: list[str] = Field(default_factory=list)
    required_integrations: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    needs_user_input: bool


class CapabilityMatch(StrictModel):
    capability_id: UUID
    provider_alias: str = Field(min_length=1, max_length=200)
    matched_fields: list[str] = Field(default_factory=list)
    uncovered_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    score_components: dict[str, float]
    match_confidence: float = Field(ge=0.0, le=1.0)
    requires_manual_verification: bool
    explanation: str = Field(min_length=1, max_length=500)


class PocDraft(StrictModel):
    scenario_background: str = Field(min_length=1, max_length=1_000)
    business_problem: str = Field(min_length=1, max_length=1_000)
    goals: list[str] = Field(default_factory=list)
    non_goals: list[str] = Field(default_factory=list)
    users_and_stakeholders: list[str] = Field(default_factory=list)
    required_data: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    business_process: list[str] = Field(default_factory=list)
    integration_points: list[str] = Field(default_factory=list)
    validation_plan: str = Field(min_length=1, max_length=1_000)
    observable_metrics: list[str] = Field(default_factory=list)
    risks_and_dependencies: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    capability_candidates: list[str] = Field(default_factory=list)
    human_confirmation_items: list[str] = Field(default_factory=list)


class MatchingAgentOutput(StrictModel):
    capability_matches: list[CapabilityMatch] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    poc_draft: PocDraft
    needs_authoritative_confirmation: bool


class ReviewIssue(StrictModel):
    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=500)
    revision_instruction: str = Field(min_length=1, max_length=500)


class SafetyReviewOutput(StrictModel):
    decision: ReviewDecision
    issues: list[ReviewIssue] = Field(default_factory=list)
    checked_claims: int = Field(ge=0)
    revision_instructions: list[str] = Field(default_factory=list)


class ToolObservation(StrictModel):
    tool_name: str = Field(min_length=1, max_length=128)
    status: ObservationStatus
    summary: str = Field(min_length=1, max_length=500)
    next_actions: list[str] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)


class AgentTraceStep(StrictModel):
    step_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    requirement_id: UUID
    step_name: str = Field(min_length=1, max_length=128)
    agent_name: str | None = Field(default=None, max_length=128)
    status: AgentStepStatus
    tool_calls: list[ToolObservation] = Field(default_factory=list)
    input_summary: str | None = Field(default=None, max_length=2_000)
    output_summary: str | None = Field(default=None, max_length=2_000)
    model_name: str | None = Field(default=None, max_length=128)
    prompt_version: str | None = Field(default=None, max_length=64)
    latency_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    retry_count: int = Field(default=0, ge=0)
    error_code: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AgentRunCreate(StrictModel):
    requirement_id: UUID
    as_of: date
    allowed_classifications: list[DataClassification] = Field(min_length=1, max_length=3)
    permission_tags: list[str] = Field(min_length=1, max_length=20)
    max_revision_count: int = Field(default=2, ge=0, le=5)


class AgentRunConfirm(StrictModel):
    approved: bool
    notes: str = Field(min_length=1, max_length=500)


class AgentWorkflowRun(StrictModel):
    run_id: UUID = Field(default_factory=uuid4)
    requirement_id: UUID
    workflow_version: str = Field(default="phase5-agent-workflow-v1", max_length=64)
    status: WorkflowRunStatus = WorkflowRunStatus.PENDING
    current_node: str = Field(default="start", max_length=128)
    revision_count: int = Field(default=0, ge=0)
    max_revision_count: int = Field(default=2, ge=0, le=5)
    pending_questions: list[str] = Field(default_factory=list)
    requirement_analysis: RequirementAgentOutput | None = None
    capability_matches: list[CapabilityMatch] = Field(default_factory=list)
    poc_draft: PocDraft | None = None
    review: SafetyReviewOutput | None = None
    steps: list[AgentTraceStep] = Field(default_factory=list)
    human_review_status: HumanReviewStatus = HumanReviewStatus.PENDING
    error_code: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
