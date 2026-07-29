from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import cast

import pytest
from sqlalchemy import Float
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.knowledge import SqlAlchemyKnowledgeRepository
from app.schemas.domain import DataClassification
from app.schemas.retrieval import (
    KnowledgeChunk,
    RetrievalQuery,
    StoredKnowledgeDocument,
)


class RecordingSession:
    def __init__(self) -> None:
        self.events: list[str] = []

    def add(self, instance: object) -> None:
        self.events.append(f"add:{type(instance).__name__}")

    def add_all(self, instances: list[object]) -> None:
        names = ",".join(type(instance).__name__ for instance in instances)
        self.events.append(f"add_all:{names}")

    async def flush(self) -> None:
        self.events.append("flush")


class PostgresStatementSession:
    def __init__(self) -> None:
        self.statement: object | None = None

    def get_bind(self) -> SimpleNamespace:
        return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    async def execute(self, statement: object) -> list[object]:
        self.statement = statement
        return []


@pytest.mark.asyncio
async def test_save_flushes_parent_document_before_dependent_chunks() -> None:
    session = RecordingSession()
    repository = SqlAlchemyKnowledgeRepository(cast(AsyncSession, session))
    document = StoredKnowledgeDocument(
        title="合成测试资料",
        document_type="synthetic_test",
        jurisdiction_id="national",
        department_id=None,
        scenario_types=["general"],
        effective_from=None,
        effective_to=None,
        source_url=None,
        source_level="synthetic",
        authority_level="reference_only",
        data_classification=DataClassification.SYNTHETIC,
        permission_tags=["public"],
        version="1.0.0",
        checksum="0" * 64,
    )
    chunk = KnowledgeChunk(
        chunk_id=f"{document.document_id.hex}:0000",
        document_id=document.document_id,
        ordinal=0,
        content="合成测试内容",
        start_char=0,
        end_char=6,
        embedding=[0.0] * 16,
        permission_tags=["public"],
    )

    await repository.save(document, [chunk])

    assert session.events == [
        "add:KnowledgeDocumentRecord",
        "flush",
        "add_all:KnowledgeChunkRecord",
        "flush",
    ]


@pytest.mark.asyncio
async def test_postgres_cosine_distance_is_a_scalar_expression() -> None:
    session = PostgresStatementSession()
    repository = SqlAlchemyKnowledgeRepository(cast(AsyncSession, session))

    await repository.list_candidates(
        RetrievalQuery(
            query="无人机政策",
            jurisdiction_id="national",
            department_id=None,
            scenario_type="general",
            as_of=date(2026, 7, 22),
            allowed_classifications=[DataClassification.PUBLIC],
            permission_tags=["public"],
            limit=3,
        ),
        [0.0] * 1024,
        embedding_profile="semantic_v2",
        embedding_model="BAAI/bge-m3",
    )

    assert session.statement is not None
    selected_columns = list(session.statement.selected_columns)  # type: ignore[attr-defined]
    assert isinstance(selected_columns[-1].type, Float)
