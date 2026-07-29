from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_interview_service
from app.schemas.domain import ScenarioTemplate
from app.schemas.interviews import (
    InterviewAnswerRequest,
    InterviewDraftPatch,
    InterviewSession,
    InterviewSessionCreate,
)
from app.services.interviews import InterviewService

router = APIRouter(prefix="/api", tags=["requirement-interviews"])


@router.get("/scenario-templates", response_model=list[ScenarioTemplate])
async def list_scenario_templates(
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> list[ScenarioTemplate]:
    return service.list_templates()


@router.post(
    "/interviews",
    response_model=InterviewSession,
    status_code=status.HTTP_201_CREATED,
)
async def start_interview(
    request: InterviewSessionCreate,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> InterviewSession:
    return await service.start(
        initial_message=request.initial_message,
        document_id=request.document_id,
        data_classification=request.data_classification,
        max_question_rounds=request.max_question_rounds,
    )


@router.get("/interviews/{session_id}", response_model=InterviewSession)
async def get_interview(
    session_id: UUID,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> InterviewSession:
    return await service.get(session_id)


@router.post("/interviews/{session_id}/answers", response_model=InterviewSession)
async def answer_interview(
    session_id: UUID,
    request: InterviewAnswerRequest,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> InterviewSession:
    return await service.answer(session_id, request.message)


@router.patch("/interviews/{session_id}/draft", response_model=InterviewSession)
async def edit_interview_draft(
    session_id: UUID,
    request: InterviewDraftPatch,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> InterviewSession:
    return await service.edit_draft(session_id, request.changes)


@router.post("/interviews/{session_id}/confirm", response_model=InterviewSession)
async def confirm_interview(
    session_id: UUID,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> InterviewSession:
    return await service.confirm(session_id)
