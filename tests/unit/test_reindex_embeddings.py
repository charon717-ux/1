from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.cli import reindex_embeddings
from app.config import Settings
from app.db.base import Base
from app.db.models import KnowledgeChunkRecord, KnowledgeDocumentRecord
from app.db.session import Database
from app.retrieval.embedding import EmbeddingProviderError


class SemanticEmbeddingProvider:
    dimensions = 1024
    model_name = "semantic-test-v1"
    profile_name = "semantic_v2"

    def __init__(self) -> None:
        self.batch_sizes: list[int] = []

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.batch_sizes.append(len(texts))
        return [[float(index + 1)] * self.dimensions for index, _ in enumerate(texts)]


def _settings() -> Settings:
    return Settings(_env_file=None)


def _override_database(monkeypatch: pytest.MonkeyPatch, database: Database) -> None:
    def get_database() -> Database:
        return database

    get_database.cache_clear = lambda: None  # type: ignore[attr-defined]
    monkeypatch.setattr(reindex_embeddings, "get_database", get_database)


async def _seed_chunks(database: Database) -> None:
    document_id = uuid4()
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with database.session_factory() as session:
        session.add(
            KnowledgeDocumentRecord(
                id=document_id,
                title="公开政策测试文档",
                document_type="public_policy",
                jurisdiction_id="national",
                department_id=None,
                scenario_types=["general"],
                effective_from=date(2026, 1, 1),
                effective_to=None,
                source_url="https://example.gov.cn/policy",
                source_level="official_public",
                authority_level="reference_only",
                data_classification="public",
                permission_tags=["public"],
                version="1.0.0",
                checksum="a" * 64,
            )
        )
        for ordinal in range(4):
            is_current = ordinal == 3
            session.add(
                KnowledgeChunkRecord(
                    chunk_id=f"chunk-{ordinal}",
                    document_id=document_id,
                    ordinal=ordinal,
                    content=f"测试分块 {ordinal}",
                    start_char=ordinal * 10,
                    end_char=ordinal * 10 + 5,
                    embedding=[0.0] * 16,
                    semantic_embedding=[0.25] * 1024 if ordinal in {0, 3} else None,
                    semantic_embedding_profile="semantic_v2" if is_current else None,
                    semantic_embedding_model="semantic-test-v1" if is_current else None,
                    semantic_embedding_updated_at=None,
                    permission_tags=["public"],
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_reindex_dry_run_batches_null_metadata_and_is_idempotent(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = Database(f"sqlite+aiosqlite:///{(tmp_path / 'reindex.db').as_posix()}")
    await _seed_chunks(database)
    provider = SemanticEmbeddingProvider()
    monkeypatch.setattr(reindex_embeddings, "build_embedding_provider", lambda _: provider)
    _override_database(monkeypatch, database)

    dry_run = await reindex_embeddings.reindex_semantic_embeddings(
        _settings(), dry_run=True, batch_size=2
    )

    assert dry_run["total_chunks"] == 4
    assert dry_run["pending_chunks"] == 3
    assert dry_run["indexed_chunks"] == 0
    assert provider.batch_sizes == []

    first_run = await reindex_embeddings.reindex_semantic_embeddings(
        _settings(), dry_run=False, batch_size=2
    )
    second_run = await reindex_embeddings.reindex_semantic_embeddings(
        _settings(), dry_run=False, batch_size=2
    )

    assert first_run["indexed_chunks"] == 3
    assert first_run["pending_chunks"] == 0
    assert second_run["indexed_chunks"] == 0
    assert provider.batch_sizes == [2, 1]

    async with database.session_factory() as session:
        chunks = list(
            (
                await session.scalars(
                    select(KnowledgeChunkRecord).order_by(KnowledgeChunkRecord.chunk_id)
                )
            ).all()
        )
    await database.dispose()
    assert all(chunk.semantic_embedding_profile == "semantic_v2" for chunk in chunks)
    assert all(chunk.semantic_embedding_model == "semantic-test-v1" for chunk in chunks)


def test_pending_profile_comparison_compiles_null_safe_for_postgresql() -> None:
    statement = select(KnowledgeChunkRecord.chunk_id).where(
        KnowledgeChunkRecord.semantic_embedding_profile.is_distinct_from("semantic_v2")
    )

    compiled = str(statement.compile(dialect=postgresql.dialect()))

    assert "IS DISTINCT FROM" in compiled


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (EmbeddingProviderError("provider unavailable"), "provider unavailable"),
        (SQLAlchemyError("database unavailable"), "database unavailable"),
    ],
)
def test_reindex_main_returns_stable_error_for_provider_and_database_failures(
    error: Exception,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def fail(*args: Any, **kwargs: Any) -> dict[str, int | str | bool]:
        raise error

    monkeypatch.setattr(reindex_embeddings, "reindex_semantic_embeddings", fail)
    monkeypatch.setattr(sys, "argv", ["reindex_embeddings"])

    assert reindex_embeddings.main() == 1
    assert capsys.readouterr().out.strip() == f"reindex_error={message}"


def test_reindex_main_rejects_out_of_range_batch_size(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["reindex_embeddings", "--batch-size", "0"])

    assert reindex_embeddings.main() == 2
    assert capsys.readouterr().out.strip() == ("reindex_error=batch-size must be between 1 and 128")
