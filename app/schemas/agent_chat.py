from __future__ import annotations

from typing import Literal

from pydantic import AnyHttpUrl, Field, field_validator

from app.schemas.conversation_state import ConversationState
from app.schemas.domain import AgentAction, DataClassification, StrictModel
from app.schemas.pipeline import RequirementPipelineResponse

__all__ = ["AgentAction"]


class AgentHistoryMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        return value.strip()


class AgentChatTurnRequest(StrictModel):
    conversation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    history: list[AgentHistoryMessage] = Field(default_factory=list, max_length=24)
    analysis_summary: str | None = Field(default=None, max_length=4000)
    conversation_state: ConversationState | None = Field(
        default=None,
        description="Structured server-side state from a previous turn. "
        "When absent, the backend will attempt to restore it from the store.",
    )
    data_classification: DataClassification = DataClassification.INTERNAL_DEMO

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str) -> str:
        return value.strip()


class AgentEvent(StrictModel):
    kind: Literal["planning", "tool", "analysis", "answer"]
    label: str = Field(min_length=1, max_length=120)
    detail: str | None = Field(default=None, max_length=500)
    status: Literal["running", "completed", "skipped", "failed"] = "completed"
    tool_name: str | None = Field(default=None, max_length=80)


class AgentCitation(StrictModel):
    source_kind: Literal["policy_library", "public_web"]
    title: str = Field(min_length=1, max_length=400)
    excerpt: str = Field(default="", max_length=1000)
    source_url: AnyHttpUrl | None = None
    jurisdiction_id: str | None = Field(default=None, max_length=128)
    document_id: str | None = Field(default=None, max_length=128)
    policy_id: str | None = Field(default=None, max_length=128)
    issuer: str | None = Field(default=None, max_length=256)
    document_number: str | None = Field(default=None, max_length=128)
    locator: str | None = Field(default=None, max_length=256)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    support_status: str = Field(default="unverifiable", max_length=32)


class AgentChatTurnResponse(StrictModel):
    conversation_id: str = Field(min_length=1, max_length=128)
    action: AgentAction
    answer: str = Field(min_length=1, max_length=8000)
    events: list[AgentEvent] = Field(default_factory=list, max_length=12)
    citations: list[AgentCitation] = Field(default_factory=list, max_length=20)
    pipeline: RequirementPipelineResponse | None = None
