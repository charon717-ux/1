from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db.models import KnowledgeChunkRecord
from app.db.session import get_database
from app.provider_factory import build_embedding_provider
from app.retrieval.embedding import EmbeddingProviderError


class ReindexEmbeddingError(RuntimeError):
    pass


async def reindex_semantic_embeddings(
    settings: Settings,
    *,
    dry_run: bool,
    batch_size: int,
) -> dict[str, int | str | bool]:
    provider = build_embedding_provider(settings)
    if provider.profile_name != "semantic_v2" or provider.dimensions != 1024:
        raise ReindexEmbeddingError(
            "Semantic reindex requires the configured 1024-dimensional real embedding provider"
        )
    database = get_database()
    try:
        async with database.session_factory() as session:
            total = int(
                await session.scalar(select(func.count(KnowledgeChunkRecord.chunk_id))) or 0
            )
            pending_filter = or_(
                KnowledgeChunkRecord.semantic_embedding.is_(None),
                KnowledgeChunkRecord.semantic_embedding_profile.is_distinct_from(
                    provider.profile_name
                ),
                KnowledgeChunkRecord.semantic_embedding_model.is_distinct_from(provider.model_name),
            )
            pending = int(
                await session.scalar(
                    select(func.count(KnowledgeChunkRecord.chunk_id)).where(pending_filter)
                )
                or 0
            )
            if dry_run:
                return {
                    "dry_run": True,
                    "total_chunks": total,
                    "pending_chunks": pending,
                    "indexed_chunks": 0,
                    "profile": provider.profile_name,
                    "model": provider.model_name,
                }

            indexed = 0
            while True:
                records = list(
                    (
                        await session.scalars(
                            select(KnowledgeChunkRecord)
                            .where(pending_filter)
                            .order_by(KnowledgeChunkRecord.chunk_id)
                            .limit(batch_size)
                        )
                    ).all()
                )
                if not records:
                    break
                embeddings = await provider.embed_documents([record.content for record in records])
                updated_at = datetime.now(UTC)
                for record, embedding in zip(records, embeddings, strict=True):
                    record.semantic_embedding = embedding
                    record.semantic_embedding_profile = provider.profile_name
                    record.semantic_embedding_model = provider.model_name
                    record.semantic_embedding_updated_at = updated_at
                await session.commit()
                indexed += len(records)
            return {
                "dry_run": False,
                "total_chunks": total,
                "pending_chunks": max(pending - indexed, 0),
                "indexed_chunks": indexed,
                "profile": provider.profile_name,
                "model": provider.model_name,
            }
    finally:
        await database.dispose()
        get_database.cache_clear()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backfill the semantic_v2 embedding column")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch-size", type=int, default=32)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if not 1 <= args.batch_size <= 128:
        print("reindex_error=batch-size must be between 1 and 128")
        return 2
    try:
        result = asyncio.run(
            reindex_semantic_embeddings(
                Settings(),
                dry_run=args.dry_run,
                batch_size=args.batch_size,
            )
        )
    except (EmbeddingProviderError, ReindexEmbeddingError, SQLAlchemyError, ValueError) as exc:
        print(f"reindex_error={exc}")
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
