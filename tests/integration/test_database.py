from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import (
    DocumentAuditEventRecord,
    InterviewMessageRecord,
    ScenarioTemplateRecord,
)
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.repositories.documents import InMemoryDocumentRepository, SqlAlchemyDocumentRepository
from app.repositories.interviews import SqlAlchemyInterviewRepository
from app.schemas.domain import DataClassification
from app.services.document_ingestion import DocumentIngestionService
from app.services.interviews import InterviewService

EXPECTED_TABLES = {
    "agent_runs",
    "agent_steps",
    "capability_profiles",
    "document_audit_events",
    "evidence_references",
    "interview_messages",
    "interview_sessions",
    "knowledge_documents",
    "requirement_drafts",
    "scenario_templates",
    "uploaded_documents",
}


@pytest.mark.asyncio
async def test_sqlalchemy_metadata_and_async_session_round_trip() -> None:
    assert EXPECTED_TABLES <= set(Base.metadata.tables)

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        session.add(
            ScenarioTemplateRecord(
                scenario_type="urban_governance",
                version="1.0",
                required_fields=["jurisdiction_id", "frequency"],
                optional_fields=[],
                recommended_questions=["任务区域在哪里？"],
                typical_stakeholders=[],
                typical_outputs=[],
                required_evidence_types=[],
                forbidden_assumptions=[],
            )
        )
        await session.commit()
        record = await session.scalar(
            select(ScenarioTemplateRecord).where(
                ScenarioTemplateRecord.scenario_type == "urban_governance"
            )
        )

    await engine.dispose()
    assert record is not None
    assert record.required_fields == ["jurisdiction_id", "frequency"]


@pytest.mark.asyncio
async def test_document_repository_persists_metadata_and_audit_events() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        service = DocumentIngestionService(
            repository=SqlAlchemyDocumentRepository(session),
        )
        document = await service.ingest(
            filename="公开需求.txt",
            declared_mime="text/plain",
            content="河道巡查合成需求".encode(),
            data_classification=DataClassification.SYNTHETIC,
            classification_confirmed=True,
        )
        await session.commit()

    async with session_factory() as session:
        repository = SqlAlchemyDocumentRepository(session)
        restored = await repository.get(document.document_id)
        audit_count = await session.scalar(
            select(func.count()).select_from(DocumentAuditEventRecord)
        )

    await engine.dispose()
    assert restored is not None
    assert restored.content_hash == document.content_hash
    assert restored.extracted_text == "河道巡查合成需求"
    assert audit_count == 3


@pytest.mark.asyncio
async def test_interview_repository_persists_draft_and_message_history() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        service = InterviewService(
            repository=SqlAlchemyInterviewRepository(session),
            document_repository=InMemoryDocumentRepository(),
            extraction_model=DeterministicFakeInterviewModel(),
        )
        interview = await service.start(
            initial_message="我们想用无人机巡查河道。",
            document_id=None,
            data_classification=DataClassification.SYNTHETIC,
            max_question_rounds=5,
        )
        await session.commit()

    async with session_factory() as session:
        restored = await SqlAlchemyInterviewRepository(session).get(interview.session_id)
        message_count = await session.scalar(
            select(func.count()).select_from(InterviewMessageRecord)
        )

    await engine.dispose()
    assert restored is not None
    assert restored.draft.id == interview.draft.id
    assert restored.draft.missing_information == interview.draft.missing_information
    restored_roles = [message.role for message in restored.messages]
    original_roles = [message.role for message in interview.messages]
    assert restored_roles == original_roles
    assert message_count == 2


def test_alembic_upgrade_creates_phase_one_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "migration.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")

    command.upgrade(config, "head")

    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
        with engine.connect() as connection:
            scenario_types = set(
                connection.execute(select(ScenarioTemplateRecord.scenario_type)).scalars()
            )
        assert {
            "urban_governance_inspection",
            "emergency_flood_control",
            "infrastructure_inspection",
        } <= scenario_types
    finally:
        engine.dispose()
