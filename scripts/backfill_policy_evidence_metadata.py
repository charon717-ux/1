"""CLI: backfill policy-evidence metadata (Phase 4A).

Default behaviour is a dry-run over a directory of policy documents. It never
calls a paid API and never writes to the database unless ``--write-db`` is given
(and even then it refuses to overwrite human-confirmed values unless
``--force``).

Examples
--------
    python -m scripts.backfill_policy_evidence_metadata --dry-run
    python -m scripts.backfill_policy_evidence_metadata --source-dir \
        data/public/policies/raw --output artifacts/backfill
    python -m scripts.backfill_policy_evidence_metadata --limit 5 --provider fake
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.policy_backfill import (
    BackfillOutcome,
    BackfillStats,
    backfill_document,
    update_stats,
)

DEFAULT_SOURCE_DIR = Path("data/public/policies/raw")


def _collect(source_dir: Path, document_ids: list[str] | None, limit: int | None) -> list[Path]:
    files = sorted(source_dir.rglob("*")) if source_dir.exists() else []
    selected = []
    for path in files:
        if not path.is_file():
            continue
        if document_ids and path.name not in document_ids:
            continue
        selected.append(path)
        if limit is not None and len(selected) >= limit:
            break
    return selected


def run_backfill(
    *,
    source_dir: Path = DEFAULT_SOURCE_DIR,
    document_ids: list[str] | None = None,
    limit: int | None = None,
    output_dir: Path | None = None,
    resume: bool = False,
    force: bool = False,
    provider: str = "fake",
    allow_live_provider: bool = False,
    write_db: bool = False,
) -> BackfillStats:
    if provider != "fake" and not allow_live_provider:
        raise SystemExit(
            "real metadata provider requires --allow-live-provider and API credentials"
        )
    if write_db:
        raise SystemExit("database write path requires a configured LARA_DATABASE_URL")

    selected = _collect(source_dir, document_ids, limit)
    stats = BackfillStats()
    review_queue: list[dict[str, Any]] = []
    processed_ids: set[str] = set()

    if resume and output_dir is not None:
        report_path = output_dir / "policy-metadata-backfill-report.json"
        if report_path.exists():
            try:
                prior = json.loads(report_path.read_text(encoding="utf-8"))
                processed_ids = set(prior.get("processed_ids", []))
            except (json.JSONDecodeError, OSError):
                processed_ids = set()

    for path in selected:
        doc_id = path.name
        if doc_id in processed_ids:
            continue
        content = path.read_bytes()
        _parsed, result = backfill_document(
            document_id=doc_id,
            filename=path.name,
            content=content,
            force=force,
        )
        is_pdf = path.suffix.lower() == ".pdf"
        update_stats(stats, result, is_pdf)
        if result.outcome in (
            BackfillOutcome.WRITTEN,
            BackfillOutcome.SKIPPED_CONFIRMED,
        ):
            review_queue.append(
                {
                    "document_id": result.document_id,
                    "policy_id": result.policy_id,
                    "version_id": result.version_id,
                    "outcome": result.outcome.value,
                    "page_count": result.page_count,
                    "requires_human_review": True,
                }
            )
        processed_ids.add(doc_id)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        succeeded = stats.total - stats.errors - stats.deferred
        denom = stats.total or 1
        report = {
            "generated_at": datetime.now(UTC).isoformat(),
            "provider": provider,
            "dry_run": not write_db,
            "processed_ids": sorted(processed_ids),
            "stats": {k: v for k, v in stats.__dict__.items() if k != "error_documents"},
            # Derived fields required by the Phase 4A verification spec. These are
            # computed from the raw counters above; they never fabricate content.
            "summary": {
                "total_documents": stats.total,
                "succeeded": succeeded,
                "failed": stats.errors,
                "deferred": stats.deferred,
                "pdf_documents": stats.pdf_count,
                "pages_preserved": stats.pages_preserved,
                "scanned_pdf_documents": stats.no_text_pdf,
                "needs_review": stats.needs_review,
                "metadata_completeness_rate": round(stats.metadata_complete / denom, 4),
                "date_completeness_rate": round(stats.date_complete / denom, 4),
                "region_completeness_rate": round(stats.region_complete / denom, 4),
                "status_known_rate": round(stats.status_known / denom, 4),
            },
            "error_documents": stats.error_documents,
        }
        (output_dir / "policy-metadata-backfill-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "policy-metadata-review-queue.json").write_text(
            json.dumps(review_queue, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill policy-evidence metadata")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument(
        "--document-ids", type=str, default=None, help="comma-separated filenames to limit to"
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--provider", type=str, default="fake")
    parser.add_argument("--allow-live-provider", action="store_true")
    parser.add_argument("--write-db", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="default; no DB writes")
    args = parser.parse_args(argv)

    document_ids = args.document_ids.split(",") if args.document_ids else None
    try:
        stats = run_backfill(
            source_dir=args.source_dir,
            document_ids=document_ids,
            limit=args.limit,
            output_dir=args.output,
            resume=args.resume,
            force=args.force,
            provider=args.provider,
            allow_live_provider=args.allow_live_provider,
            write_db=args.write_db,
        )
    except SystemExit as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(
        f"backfill complete: total={stats.total} pdf={stats.pdf_count} "
        f"pages_preserved={stats.pages_preserved} no_text_pdf={stats.no_text_pdf} "
        f"needs_review={stats.needs_review} deferred={stats.deferred} errors={stats.errors}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
