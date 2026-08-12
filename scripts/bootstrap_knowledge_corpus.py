"""Bootstrap: ingest policy corpus processed files into the knowledge database.

Reads metadata from data/public/policies manifest and phase8_sources, reads the
processed .txt files, and POSTs each document to the running API's
/api/knowledge/documents endpoint.

Usage:
    python scripts/bootstrap_knowledge_corpus.py
    python scripts/bootstrap_knowledge_corpus.py --api-base http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
POLICIES_DIR = PROJECT_ROOT / "data" / "public" / "policies"
PROCESSED_DIR = POLICIES_DIR / "processed"
PHASE8_PROCESSED_DIR = PROCESSED_DIR / "phase8"
RAW_DIR = POLICIES_DIR / "raw"
PHASE8_RAW_DIR = RAW_DIR / "phase8"

# ---- Document registry: maps processed filename → metadata ----

def _load_manifest() -> list[dict[str, Any]]:
    with open(POLICIES_DIR / "manifest.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("documents", [])


def _load_phase8() -> list[dict[str, Any]]:
    with open(POLICIES_DIR / "phase8_sources.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("sources", [])


def _find_processed_text(source_id: str, title: str) -> str | None:
    """Try to find the processed .txt file for a given source_id."""
    # Direct match in processed/
    candidates = [
        PROCESSED_DIR / f"{source_id}.txt",
        PHASE8_PROCESSED_DIR / f"{source_id}.txt",
    ]
    for path in candidates:
        if path.exists():
            return path.read_text(encoding="utf-8")
    return None


def _source_id_from_filename(filename: str) -> str:
    """Derive source_id from a raw filename."""
    name = Path(filename).stem
    # Remove common suffixes
    for suffix in ["-2023", "-2024", "-2025", "-2026"]:
        name = name.removesuffix(suffix)
    return name


def build_registry() -> list[dict[str, Any]]:
    """Build a unified registry of documents to ingest.

    Only includes national, shandong, and jinan jurisdictions.
    """
    registry: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # Load metadata sources
    manifest_docs = _load_manifest()
    phase8_sources = _load_phase8()

    # Map filename stem → manifest entry (for national docs)
    manifest_by_stem: dict[str, dict[str, Any]] = {}
    for doc in manifest_docs:
        stem = Path(doc["filename"]).stem
        manifest_by_stem[stem] = doc

    # Phase 8 source_id → source entry
    phase8_by_id: dict[str, dict[str, Any]] = {s["source_id"]: s for s in phase8_sources}

    # ---- National documents from manifest ----
    for doc in manifest_docs:
        source_id = doc["policy_id"]
        if source_id in seen_ids:
            continue

        # Find processed text
        filename = doc["filename"]
        stem = Path(filename).stem
        txt_paths = [
            PROCESSED_DIR / f"{stem}.txt",
            PROCESSED_DIR / f"{source_id}.txt",
        ]
        content = None
        for p in txt_paths:
            if p.exists():
                content = p.read_text(encoding="utf-8")
                break

        if not content:
            print(f"  SKIP (no processed text): {source_id} — {doc['title']}", file=sys.stderr)
            continue

        seen_ids.add(source_id)
        registry.append({
            "source_id": source_id,
            "title": doc["title"],
            "content": content,
            "document_type": doc.get("document_type", "national_regulation"),
            "jurisdiction_id": doc.get("jurisdiction_id", "national"),
            "department_id": doc.get("department_id"),
            "scenario_types": doc.get("scenario_types", ["general"]),
            "effective_from": _parse_date(doc.get("effective_from")),
            "effective_to": _parse_date(doc.get("effective_to")),
            "source_url": doc.get("download_url") or doc.get("source_page_url"),
            "source_level": doc.get("source_level", "national_official"),
            "authority_level": doc.get("authority_level", "national_regulation"),
            "version": doc.get("version", doc.get("document_number", "1.0")),
        })

    # ---- Target jurisdictions for Phase 8 docs ----
    TARGET_JURISDICTIONS = {"national", "shandong", "jinan"}

    for source in phase8_sources:
        source_id = source["source_id"]
        jurisdiction = source.get("jurisdiction_id", "")

        # Only ingest national, shandong, and jinan docs
        if jurisdiction not in TARGET_JURISDICTIONS:
            continue

        if source_id in seen_ids:
            continue

        # Find processed text
        txt_paths = [
            PHASE8_PROCESSED_DIR / f"{source_id}.txt",
            PROCESSED_DIR / f"{source_id}.txt",
        ]
        content = None
        for p in txt_paths:
            if p.exists():
                content = p.read_text(encoding="utf-8")
                break

        if not content:
            print(f"  SKIP (no processed text): {source_id} — {source['title']}", file=sys.stderr)
            continue

        # Map document_type to normalized categories
        doc_type = source.get("document_type", "policy")
        if doc_type in ("official_policy_release", "local_policy", "local_government_rule"):
            doc_type = "local_policy"
        elif doc_type == "policy_interpretation":
            doc_type = "policy_interpretation"
        elif doc_type == "official_news":
            doc_type = "official_roundup"
        elif doc_type in ("regulatory_notice", "normative_document"):
            doc_type = "regulatory_notice"

        seen_ids.add(source_id)
        registry.append({
            "source_id": source_id,
            "title": source["title"],
            "content": content,
            "document_type": doc_type,
            "jurisdiction_id": jurisdiction,
            "department_id": None,
            "scenario_types": ["general"],
            "effective_from": _parse_date(source.get("published_on")),
            "effective_to": _parse_date(source.get("effective_to")),
            "source_url": source.get("url"),
            "source_level": _map_source_level(source, jurisdiction),
            "authority_level": _map_authority_level(source),
            "version": source.get("published_on", "1.0"),
        })

    return registry


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except (ValueError, TypeError):
        return None


def _map_source_level(source: dict[str, Any], jurisdiction: str) -> str:
    if jurisdiction == "national":
        return "national_official"
    elif jurisdiction == "shandong":
        return "provincial_official"
    elif jurisdiction == "jinan":
        return "municipal_official"
    return "local_official"


def _map_authority_level(source: dict[str, Any]) -> str:
    dt = source.get("document_type", "")
    if dt in ("law",):
        return "law"
    elif dt in ("administrative_regulation", "departmental_rule"):
        return "administrative_regulation"
    elif dt in ("local_government_rule",):
        return "local_regulation"
    elif dt in ("local_policy", "official_policy_release"):
        return "local_policy"
    elif dt == "policy_interpretation":
        return "policy_interpretation"
    return "policy_document"


async def ingest_document(
    client: httpx.AsyncClient,
    api_base: str,
    doc: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """POST a single document to the knowledge API."""
    payload = {
        "title": doc["title"][:200],
        "content": doc["content"],
        "document_type": doc["document_type"],
        "jurisdiction_id": doc["jurisdiction_id"],
        "department_id": doc.get("department_id"),
        "scenario_types": doc.get("scenario_types", ["general"]),
        "effective_from": doc["effective_from"].isoformat() if doc["effective_from"] else None,
        "effective_to": doc["effective_to"].isoformat() if doc["effective_to"] else None,
        "source_url": doc["source_url"] or "https://example.com/placeholder",
        "source_level": doc["source_level"],
        "authority_level": doc["authority_level"],
        "data_classification": "public",
        "permission_tags": ["public"],
        "version": doc["version"][:64],
    }

    if dry_run:
        content_hash = hashlib.sha256(doc["content"].encode()).hexdigest()[:16]
        return {
            "source_id": doc["source_id"],
            "title": doc["title"],
            "jurisdiction": doc["jurisdiction_id"],
            "status": "dry_run",
            "content_hash": content_hash,
            "content_len": len(doc["content"]),
        }

    try:
        resp = await client.post(
            f"{api_base}/api/knowledge/documents",
            json=payload,
            timeout=120.0,
        )
        resp.raise_for_status()
        result = resp.json()
        return {
            "source_id": doc["source_id"],
            "title": doc["title"],
            "jurisdiction": doc["jurisdiction_id"],
            "status": "ingested",
            "document_id": result.get("document_id"),
            "chunk_count": result.get("chunk_count"),
        }
    except httpx.HTTPStatusError as exc:
        return {
            "source_id": doc["source_id"],
            "title": doc["title"],
            "jurisdiction": doc["jurisdiction_id"],
            "status": "error",
            "error": f"HTTP {exc.response.status_code}: {exc.response.text[:300]}",
        }
    except Exception as exc:
        return {
            "source_id": doc["source_id"],
            "title": doc["title"],
            "jurisdiction": doc["jurisdiction_id"],
            "status": "error",
            "error": str(exc)[:300],
        }


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap knowledge corpus from processed files")
    parser.add_argument(
        "--api-base", default="http://127.0.0.1:8000", help="API base URL"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Show what would be ingested without sending"
    )
    args = parser.parse_args(argv)

    print("Building document registry...")
    registry = build_registry()
    print(f"Found {len(registry)} documents to ingest (national + shandong + jinan only)")

    if not registry:
        print("No documents found. Check data/public/policies/ directory.")
        return 1

    # Summary
    by_jurisdiction: dict[str, int] = {}
    for doc in registry:
        j = doc["jurisdiction_id"]
        by_jurisdiction[j] = by_jurisdiction.get(j, 0) + 1
    print(f"  By jurisdiction: {json.dumps(by_jurisdiction)}")

    ingested = []
    failed = []

    async with httpx.AsyncClient() as client:
        for i, doc in enumerate(registry):
            prefix = "[DRY-RUN]" if args.dry_run else f"[{i+1}/{len(registry)}]"
            print(f"  {prefix} {doc['source_id']} ({doc['jurisdiction_id']}) — {doc['title'][:80]}...")
            result = await ingest_document(client, args.api_base, doc, dry_run=args.dry_run)
            if result["status"] == "error":
                print(f"    ERROR: {result.get('error', 'unknown')}")
                failed.append(result)
            else:
                if not args.dry_run:
                    chunks = result.get("chunk_count", "?")
                    print(f"    OK — doc_id={result.get('document_id')} chunks={chunks}")
                ingested.append(result)

    print(f"\nDone: {len(ingested)} ingested, {len(failed)} failed")
    if failed:
        for f in failed:
            print(f"  FAILED: {f['source_id']}: {f.get('error')}")

    if args.dry_run:
        print("Dry run complete. Run without --dry-run to ingest.")
        return 0

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
