from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentRunRecord, AgentStepRecord
from app.schemas.agents import AgentTraceStep, AgentWorkflowRun, ToolObservation
from app.schemas.domain import AgentStepStatus


class AgentRunRepository(Protocol):
    async def save(self, run: AgentWorkflowRun) -> None: ...

    async def get(self, run_id: UUID) -> AgentWorkflowRun | None: ...


class InMemoryAgentRunRepository:
    def __init__(self) -> None:
        self.runs: dict[UUID, AgentWorkflowRun] = {}

    async def save(self, run: AgentWorkflowRun) -> None:
        self.runs[run.run_id] = run.model_copy(deep=True)

    async def get(self, run_id: UUID) -> AgentWorkflowRun | None:
        run = self.runs.get(run_id)
        return run.model_copy(deep=True) if run is not None else None


class SqlAlchemyAgentRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, run: AgentWorkflowRun) -> None:
        await self._session.merge(
            AgentRunRecord(
                run_id=run.run_id,
                requirement_id=run.requirement_id,
                workflow_version=run.workflow_version,
                status=run.status.value,
                current_node=run.current_node,
                revision_count=run.revision_count,
                max_revision_count=run.max_revision_count,
                result_data=run.model_dump(mode="json"),
                human_review_status=run.human_review_status.value,
                error_code=run.error_code,
                created_at=run.created_at,
                updated_at=run.updated_at,
            )
        )
        for step in run.steps:
            await self._session.merge(
                AgentStepRecord(
                    step_id=step.step_id,
                    run_id=run.run_id,
                    requirement_id=run.requirement_id,
                    step_name=step.step_name,
                    agent_name=step.agent_name,
                    status=step.status.value,
                    tool_calls=[item.model_dump(mode="json") for item in step.tool_calls],
                    input_summary=step.input_summary,
                    output_summary=step.output_summary,
                    model_name=step.model_name,
                    prompt_version=step.prompt_version,
                    latency_ms=step.latency_ms,
                    prompt_tokens=step.prompt_tokens,
                    completion_tokens=step.completion_tokens,
                    retry_count=step.retry_count,
                    error_code=step.error_code,
                    created_at=step.created_at,
                )
            )
        await self._session.flush()

    async def get(self, run_id: UUID) -> AgentWorkflowRun | None:
        record = await self._session.get(AgentRunRecord, run_id)
        if record is None:
            return None
        step_records = (
            await self._session.scalars(
                select(AgentStepRecord)
                .where(AgentStepRecord.run_id == run_id)
                .order_by(AgentStepRecord.created_at, AgentStepRecord.step_id)
            )
        ).all()
        run = AgentWorkflowRun.model_validate(record.result_data)
        steps = [
            AgentTraceStep(
                step_id=step.step_id,
                run_id=step.run_id,
                requirement_id=step.requirement_id or record.requirement_id,
                step_name=step.step_name,
                agent_name=step.agent_name,
                status=AgentStepStatus(step.status),
                tool_calls=[ToolObservation.model_validate(item) for item in step.tool_calls],
                input_summary=step.input_summary,
                output_summary=step.output_summary,
                model_name=step.model_name,
                prompt_version=step.prompt_version,
                latency_ms=step.latency_ms,
                prompt_tokens=step.prompt_tokens,
                completion_tokens=step.completion_tokens,
                retry_count=step.retry_count,
                error_code=step.error_code,
                created_at=step.created_at,
            )
            for step in step_records
        ]
        return run.model_copy(update={"steps": steps})
