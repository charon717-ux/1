from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from app.schemas.domain import DataClassification, RequirementDraft, ScenarioTemplate, StrictModel


class InterviewStatus(StrEnum):
    WAITING_FOR_USER = "waiting_for_user"
    READY_FOR_REVIEW = "ready_for_review"
    QUESTION_LIMIT_REACHED = "question_limit_reached"
    COMPLETED = "completed"


class InterviewRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class InterviewMessage(StrictModel):
    message_id: UUID = Field(default_factory=uuid4)
    role: InterviewRole
    content: str = Field(min_length=1, max_length=4000)
    created_at: datetime


class InterviewSession(StrictModel):
    session_id: UUID = Field(default_factory=uuid4)
    draft: RequirementDraft
    status: InterviewStatus
    source_ref: str | None = Field(default=None, max_length=256)
    question_round: int = Field(default=0, ge=0)
    max_question_rounds: int = Field(default=5, ge=1, le=10)
    prompt_version: str = Field(min_length=1, max_length=64)
    messages: list[InterviewMessage] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class InterviewSessionCreate(StrictModel):
    initial_message: str | None = Field(default=None, min_length=1, max_length=4000)
    document_id: UUID | None = None
    data_classification: DataClassification | None = None
    max_question_rounds: int = Field(default=5, ge=1, le=10)


class InterviewAnswerRequest(StrictModel):
    message: str = Field(min_length=1, max_length=4000)


EditableValue = str | list[str] | None
ScenarioType = Literal[
    "urban_governance_inspection",
    "emergency_flood_control",
    "infrastructure_inspection",
]


class InterviewDraftPatch(StrictModel):
    changes: dict[str, EditableValue] = Field(min_length=1, max_length=20)


class ExtractedRequirementFields(StrictModel):
    title: str | None = None
    scenario_type: ScenarioType | None = None
    scenario_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    department_alias: str | None = None
    jurisdiction_id: str | None = None
    business_problem: str | None = None
    task_objects: list[str] = Field(default_factory=list)
    area_description: str | None = None
    frequency: str | None = None
    timeliness_requirement: str | None = None
    expected_outputs: list[str] = Field(default_factory=list)
    stakeholders: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_scenario_confidence(self) -> Self:
        if self.scenario_type and self.scenario_confidence is None:
            raise ValueError("scenario_confidence is required with scenario_type")
        return self


class InterviewDialogueResponse(StrictModel):
    message: str = Field(min_length=1, max_length=1200)


ScenarioTemplateList = list[ScenarioTemplate]
