"""Direct database ingestion: read processed policy files and insert into knowledge tables.

Bypasses HTTP to avoid uvicorn timeout/crash issues with large payloads.
Uses the same KnowledgeService.ingest() logic but through direct DB access.

Usage:
    python scripts/direct_ingest_knowledge.py
    python scripts/direct_ingest_knowledge.py --clear  # clear existing first
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from app.db.models import KnowledgeChunkRecord, KnowledgeDocumentRecord
from app.db.session import get_database, get_sync_engine
from app.schemas.retrieval import DataClassification, KnowledgeChunk, StoredKnowledgeDocument
from app.config import Settings
from app.retrieval.chunking import DeterministicTextChunker
from app.provider_factory import build_embedding_provider

PROJECT_ROOT = Path(__file__).resolve().parent.parent
POLICIES_DIR = PROJECT_ROOT / "data" / "public" / "policies"
PROCESSED_DIR = POLICIES_DIR / "processed"
PHASE8_DIR = PROCESSED_DIR / "phase8"


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except (ValueError, TypeError):
        return None


def build_registry() -> list[dict[str, Any]]:
    """Build registry of national + shandong + jinan documents to ingest."""
    registry: list[dict[str, Any]] = []
    seen: set[str] = set()

    with open(POLICIES_DIR / "manifest.json", "r", encoding="utf-8") as f:
        manifest = json.load(f)
    with open(POLICIES_DIR / "phase8_sources.json", "r", encoding="utf-8") as f:
        phase8_data = json.load(f)
    phase8_sources = phase8_data.get("sources", [])

    # National docs from manifest
    for doc in manifest.get("documents", []):
        sid = doc["policy_id"]
        stem = Path(doc["filename"]).stem
        for p in [PROCESSED_DIR / f"{stem}.txt", PROCESSED_DIR / f"{sid}.txt"]:
            if p.exists():
                registry.append({
                    "source_id": sid,
                    "title": doc["title"],
                    "content": p.read_text(encoding="utf-8"),
                    "document_type": doc.get("document_type", "national_regulation"),
                    "jurisdiction_id": doc.get("jurisdiction_id", "national"),
                    "department_id": doc.get("department_id"),
                    "scenario_types": doc.get("scenario_types", ["general"]),
                    "effective_from": _parse_date(doc.get("effective_from")),
                    "effective_to": _parse_date(doc.get("effective_to")),
                    "source_url": doc.get("download_url") or doc.get("source_page_url"),
                    "source_level": doc.get("source_level", "national_official"),
                    "authority_level": doc.get("authority_level", "national_regulation"),
                    "version": str(doc.get("version", doc.get("document_number", "1.0"))),
                })
                seen.add(sid)
                break

    # Phase 8: national, shandong, jinan only
    TARGET = {"national", "shandong", "jinan"}
    for src in phase8_sources:
        sid = src["source_id"]
        jid = src.get("jurisdiction_id", "")
        if jid not in TARGET or sid in seen:
            continue

        for p in [PHASE8_DIR / f"{sid}.txt", PROCESSED_DIR / f"{sid}.txt"]:
            if p.exists():
                doc_type = src.get("document_type", "policy")
                if doc_type in ("official_policy_release", "local_policy", "local_government_rule"):
                    doc_type = "local_policy"
                elif doc_type == "policy_interpretation":
                    doc_type = "policy_interpretation"
                elif doc_type == "official_news":
                    doc_type = "official_roundup"
                elif doc_type in ("regulatory_notice", "normative_document", "consultation_draft_notice"):
                    doc_type = "regulatory_notice"

                source_level = {"national": "national_official", "shandong": "provincial_official", "jinan": "municipal_official"}.get(jid, "local_official")
                authority_level = {"law": "law", "administrative_regulation": "administrative_regulation", "departmental_rule": "administrative_regulation", "local_government_rule": "local_regulation"}.get(src.get("document_type", ""), "policy_document")

                registry.append({
                    "source_id": sid,
                    "title": src["title"],
                    "content": p.read_text(encoding="utf-8"),
                    "document_type": doc_type,
                    "jurisdiction_id": jid,
                    "department_id": None,
                    "scenario_types": ["general"],
                    "effective_from": _parse_date(src.get("published_on")),
                    "effective_to": _parse_date(src.get("effective_to")),
                    "source_url": src.get("url"),
                    "source_level": source_level,
                    "authority_level": authority_level,
                    "version": str(src.get("published_on", "1.0")),
                })
                seen.add(sid)
                break

    return registry


async def ingest_all(dry_run: bool = False, clear: bool = False) -> dict[str, Any]:
    registry = build_registry()
    print(f"Found {len(registry)} documents to ingest")

    by_jur: dict[str, int] = {}
    for d in registry:
        by_jur[d["jurisdiction_id"]] = by_jur.get(d["jurisdiction_id"], 0) + 1
    print(f"  By jurisdiction: {json.dumps(by_jur)}")

    if dry_run:
        for d in registry:
            h = hashlib.sha256(d["content"].encode()).hexdigest()[:12]
            print(f"  [DRY] {d['source_id']:45s} {d['jurisdiction_id']:10s} {len(d['content']):6d} chars  sha256={h}")
        return {"ingested": 0, "failed": 0, "dry_run": True}

    # Build embedding provider and chunker
    settings = Settings()
    emb_provider = build_embedding_provider(settings)
    chunker = DeterministicTextChunker()
    print(f"Embedding provider: {emb_provider.profile_name} / {emb_provider.model_name}")

    database = get_database()
    ingested = 0
    failed = 0

    try:
        async with database.session_factory() as session:
            if clear:
                # Clear existing knowledge
                from sqlalchemy import delete
                await session.execute(delete(KnowledgeChunkRecord))
                await session.execute(delete(KnowledgeDocumentRecord))
                await session.commit()
                print("Cleared existing knowledge tables")

            for i, doc in enumerate(registry):
                prefix = f"[{i+1}/{len(registry)}]"
                try:
                    title = doc["title"][:200]
                    content = doc["content"]
                    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()

                    # Check for duplicate by source_url
                    from sqlalchemy import select
                    if doc.get("source_url"):
                        existing = await session.scalar(
                            select(KnowledgeDocumentRecord).where(
                                KnowledgeDocumentRecord.source_url == doc["source_url"]
                            )
                        )
                        if existing:
                            print(f"  {prefix} SKIP (exists): {doc['source_id']}")
                            continue

                    # Create KnowledgeDocumentRecord
                    doc_record = KnowledgeDocumentRecord(
                        title=title,
                        document_type=doc["document_type"],
                        jurisdiction_id=doc["jurisdiction_id"],
                        department_id=doc.get("department_id"),
                        scenario_types=doc["scenario_types"],
                        effective_from=doc.get("effective_from"),
                        effective_to=doc.get("effective_to"),
                        source_url=doc.get("source_url"),
                        source_level=doc["source_level"],
                        authority_level=doc["authority_level"],
                        data_classification=DataClassification.PUBLIC.value,
                        permission_tags=["public"],
                        version=doc["version"],
                        checksum=checksum,
                    )
                    session.add(doc_record)
                    await session.flush()  # Get the ID

                    # Chunk the content deterministically
                    chunks = chunker.split(content)
                    if not chunks:
                        print(f"  {prefix} SKIP (empty): {doc['source_id']}")
                        failed += 1
                        continue

                    # Embed chunks
                    chunk_texts = [c.content for c in chunks]
                    embeddings = await emb_provider.embed_documents(chunk_texts)

                    # Create KnowledgeChunkRecords
                    for chunk, embedding in zip(chunks, embeddings):
                        chunk_record = KnowledgeChunkRecord(
                            chunk_id=f"{doc_record.id}:{chunk.ordinal:04d}",
                            document_id=doc_record.id,
                            ordinal=chunk.ordinal,
                            content=chunk.content,
                            start_char=chunk.start_char,
                            end_char=chunk.end_char,
                            page_start=chunk.page_start,
                            page_end=chunk.page_end,
                            embedding=embedding,
                            permission_tags=["public"],
                        )
                        session.add(chunk_record)

                    await session.commit()
                    ingested += 1
                    print(f"  {prefix} OK: {doc['source_id']} ({doc['jurisdiction_id']}) — {len(chunks)} chunks")

                except Exception as exc:
                    await session.rollback()
                    failed += 1
                    print(f"  {prefix} FAIL: {doc['source_id']}: {type(exc).__name__}: {exc}")

    finally:
        await database.dispose()
        get_database.cache_clear()

    return {"ingested": ingested, "failed": failed, "dry_run": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Direct knowledge corpus ingestion")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--clear", action="store_true", help="Clear existing knowledge before ingest")
    args = parser.parse_args(argv)

    result = asyncio.run(ingest_all(dry_run=args.dry_run, clear=args.clear))
    print(f"\nDone: {result['ingested']} ingested, {result['failed']} failed")
    if result.get("dry_run"):
        print("Dry run complete.")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
