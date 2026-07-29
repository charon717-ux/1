from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_agent_workflow_service
from app.schemas.agents import (
    AgentRunConfirm,
    AgentRunCreate,
    AgentTraceStep,
    AgentWorkflowRun,
)
from app.services.agent_workflow import AgentWorkflowService

router = APIRouter(prefix="/api/agent-runs", tags=["agent-runs"])


@router.post("", response_model=AgentWorkflowRun, status_code=status.HTTP_201_CREATED)
async def start_agent_run(
    payload: AgentRunCreate,
    service: Annotated[AgentWorkflowService, Depends(get_agent_workflow_service)],
) -> AgentWorkflowRun:
    return await service.start(payload)


@router.get("/{run_id}", response_model=AgentWorkflowRun)
async def get_agent_run(
    run_id: UUID,
    service: Annotated[AgentWorkflowService, Depends(get_agent_workflow_service)],
) -> AgentWorkflowRun:
    return await service.get(run_id)


@router.get("/{run_id}/trace", response_model=list[AgentTraceStep])
async def get_agent_trace(
    run_id: UUID,
    service: Annotated[AgentWorkflowService, Depends(get_agent_workflow_service)],
) -> list[AgentTraceStep]:
    return await service.trace(run_id)


@router.post("/{run_id}/confirm", response_model=AgentWorkflowRun)
async def confirm_agent_run(
    run_id: UUID,
    payload: AgentRunConfirm,
    service: Annotated[AgentWorkflowService, Depends(get_agent_workflow_service)],
) -> AgentWorkflowRun:
    return await service.confirm(run_id, approved=payload.approved, notes=payload.notes)
