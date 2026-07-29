from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    InterviewMessageRecord,
    InterviewSessionRecord,
    RequirementDraftRecord,
)
from app.schemas.domain import RequirementDraft
from app.schemas.interviews import (
    InterviewMessage,
    InterviewRole,
    InterviewSession,
    InterviewStatus,
)


class InterviewRepository(Protocol):
    async def save(self, session: InterviewSession) -> None: ...

    async def get(self, session_id: UUID) -> InterviewSession | None: ...


class InMemoryInterviewRepository:
    def __init__(self) -> None:
        self.sessions: dict[UUID, InterviewSession] = {}

    async def save(self, session: InterviewSession) -> None:
        self.sessions[session.session_id] = session.model_copy(deep=True)

    async def get(self, session_id: UUID) -> InterviewSession | None:
        session = self.sessions.get(session_id)
        return session.model_copy(deep=True) if session is not None else None


class SqlAlchemyInterviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, interview: InterviewSession) -> None:
        draft = interview.draft
        await self._session.merge(
            RequirementDraftRecord(
                id=draft.id,
                title=draft.title.model_dump(mode="json"),
                source_type=draft.source_type.value,
                department_alias=draft.department_alias.model_dump(mode="json"),
                jurisdiction_id=draft.jurisdiction_id.value,
                jurisdiction_value=draft.jurisdiction_id.model_dump(mode="json"),
                scenario_type=draft.scenario_type.value,
                scenario_value=draft.scenario_type.model_dump(mode="json"),
                business_problem=draft.business_problem.model_dump(mode="json"),
                requirement_data=draft.model_dump(mode="json"),
                data_classification=draft.data_classification.value,
                processing_status=draft.processing_status.value,
                human_review_status=draft.human_review_status.value,
                workflow_version=draft.workflow_version,
                created_at=draft.created_at,
                updated_at=draft.updated_at,
            )
        )
        await self._session.merge(
            InterviewSessionRecord(
                session_id=interview.session_id,
                requirement_id=draft.id,
                status=interview.status.value,
                source_ref=interview.source_ref,
                question_round=interview.question_round,
                max_question_rounds=interview.max_question_rounds,
                prompt_version=interview.prompt_version,
                created_at=interview.created_at,
                updated_at=interview.updated_at,
            )
        )
        for sequence_number, message in enumerate(interview.messages):
            await self._session.merge(
                InterviewMessageRecord(
                    message_id=message.message_id,
                    session_id=interview.session_id,
                    sequence_number=sequence_number,
                    role=message.role.value,
                    content=message.content,
                    created_at=message.created_at,
                )
            )
        await self._session.flush()

    async def get(self, session_id: UUID) -> InterviewSession | None:
        record = await self._session.get(InterviewSessionRecord, session_id)
        if record is None:
            return None
        requirement = await self._session.get(RequirementDraftRecord, record.requirement_id)
        if requirement is None:
            return None
        message_records = (
            await self._session.scalars(
                select(InterviewMessageRecord)
                .where(InterviewMessageRecord.session_id == session_id)
                .order_by(InterviewMessageRecord.sequence_number)
            )
        ).all()
        return InterviewSession(
            session_id=record.session_id,
            draft=RequirementDraft.model_validate(requirement.requirement_data),
            status=InterviewStatus(record.status),
            source_ref=record.source_ref,
            question_round=record.question_round,
            max_question_rounds=record.max_question_rounds,
            prompt_version=record.prompt_version,
            messages=[
                InterviewMessage(
                    message_id=message.message_id,
                    role=InterviewRole(message.role),
                    content=message.content,
                    created_at=message.created_at,
                )
                for message in message_records
            ],
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
