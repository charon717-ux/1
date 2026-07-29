from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.repositories.knowledge import SqlAlchemyKnowledgeRepository
from app.schemas.domain import DataClassification
from app.schemas.retrieval import KnowledgeDocumentCreate, RetrievalQuery
from app.services.knowledge import KnowledgeRetrievalService


def request() -> KnowledgeDocumentCreate:
    return KnowledgeDocumentCreate(
        title="A区河道巡查公开改写指引",
        content="河道巡查发现异常后形成问题清单并及时告警。",
        document_type="public_guideline",
        jurisdiction_id="A区",
        department_id="水务部门",
        scenario_types=["urban_governance_inspection"],
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        source_url="https://example.com/a-guideline",
        source_level="public_rewrite",
        authority_level="reference_only",
        data_classification=DataClassification.SYNTHETIC,
        permission_tags=["analyst"],
        version="1.0.0",
    )


@pytest.mark.asyncio
async def test_sql_repository_round_trip_and_scoped_search() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        service = KnowledgeRetrievalService(repository=SqlAlchemyKnowledgeRepository(session))
        indexed = await service.ingest(request())
        await session.commit()

    async with session_factory() as session:
        service = KnowledgeRetrievalService(repository=SqlAlchemyKnowledgeRepository(session))
        response = await service.search(
            RetrievalQuery(
                query="河道巡查异常告警",
                jurisdiction_id="A区",
                department_id="水务部门",
                scenario_type="urban_governance_inspection",
                as_of=date(2026, 7, 16),
                allowed_classifications=[DataClassification.SYNTHETIC],
                permission_tags=["analyst"],
                limit=3,
            )
        )

    await engine.dispose()
    assert response.results[0].evidence.document_id == indexed.document_id


def test_phase_four_migration_adds_pgvector_ready_knowledge_chunks(tmp_path: Path) -> None:
    database_path = tmp_path / "migration.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")

    command.upgrade(config, "head")

    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        inspector = inspect(engine)
        assert "knowledge_chunks" in inspector.get_table_names()
        assert {"permission_tags", "content", "embedding"} <= {
            column["name"] for column in inspector.get_columns("knowledge_chunks")
        }
        assert "permission_tags" in {
            column["name"] for column in inspector.get_columns("knowledge_documents")
        }
    finally:
        engine.dispose()
