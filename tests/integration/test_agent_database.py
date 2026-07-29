from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import AgentStepRecord, CapabilityProfileRecord
from app.repositories.agent_runs import SqlAlchemyAgentRunRepository
from app.repositories.capabilities import SqlAlchemyCapabilityRepository
from app.repositories.requirements import SqlAlchemyRequirementRepository
from app.schemas.agents import AgentRunCreate, WorkflowRunStatus
from app.schemas.domain import DataClassification
from app.services.agent_workflow import AgentWorkflowService
from tests.helpers.agents import DEFAULT_RUN_DATE, capability_profile, complete_requirement


@pytest.mark.asyncio
async def test_sql_repositories_persist_capability_run_and_trace_round_trip() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    requirement = complete_requirement()
    async with session_factory() as session:
        requirement_repository = SqlAlchemyRequirementRepository(session)
        capability_repository = SqlAlchemyCapabilityRepository(session)
        run_repository = SqlAlchemyAgentRunRepository(session)
        await requirement_repository.save(requirement)
        await capability_repository.save(capability_profile())
        service = AgentWorkflowService(
            requirement_repository=requirement_repository,
            capability_repository=capability_repository,
            run_repository=run_repository,
        )
        run = await service.start(
            AgentRunCreate(
                requirement_id=requirement.id,
                as_of=DEFAULT_RUN_DATE,
                allowed_classifications=[DataClassification.SYNTHETIC],
                permission_tags=["analyst"],
                max_revision_count=2,
            )
        )
        await session.commit()

    async with session_factory() as session:
        restored = await SqlAlchemyAgentRunRepository(session).get(run.run_id)
        trace_count = await session.scalar(select(func.count()).select_from(AgentStepRecord))

    await engine.dispose()
    assert restored is not None
    assert restored.status is WorkflowRunStatus.WAITING_FOR_HUMAN
    assert restored.poc_draft is not None
    assert trace_count == len(run.steps)


def test_phase_five_migration_extends_agent_runs_and_seeds_synthetic_capabilities(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "migration.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")

    command.upgrade(config, "head")

    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        columns = {column["name"] for column in inspect(engine).get_columns("agent_runs")}
        assert {
            "current_node",
            "revision_count",
            "max_revision_count",
            "result_data",
            "human_review_status",
        } <= columns
        with engine.connect() as connection:
            synthetic_count = connection.scalar(
                select(func.count())
                .select_from(CapabilityProfileRecord)
                .where(CapabilityProfileRecord.is_synthetic.is_(True))
            )
        assert synthetic_count == 3
    finally:
        engine.dispose()
