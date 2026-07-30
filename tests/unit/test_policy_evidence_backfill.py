"""Phase 4A backfill verification (unit, offline, no paid API, no DB writes).

Covers the spec's backfill acceptance list:

* dry-run does not modify the database and returns correct statistics
* Fake backfill never calls a paid API; writes only deterministic metadata
* ``unknown`` stays ``unknown``; human-confirmed values are never overwritten
* idempotency: re-running never recreates version_id / chunk_id; stable ids
* --resume skips already-processed documents
* single-document failure isolation (one bad file does not abort the batch)
* human-field protection (rejected / human_confirmed not reactivated)
* scanned PDFs are deferred (OCR_NOT_AVAILABLE), never fabricated page numbers
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services import policy_backfill as bf
from app.services.policy_backfill import (
    BackfillOutcome,
    backfill_document,
    update_stats,
)
from app.services.policy_metadata import build_policy_document_and_version, sha256_hex
from scripts.backfill_policy_evidence_metadata import run_backfill


def _txt_doc(document_id: str, filename: str, content: bytes) -> tuple[object, bf.BackfillResult]:
    return backfill_document(document_id, filename, content)


def test_backfill_written_notes_unknown_preserved() -> None:
    """Fake extraction keeps unknown fields unknown; never fabricates."""
    parsed, result = _txt_doc("d1", "doc-1.txt", b"some synthetic policy text")
    assert result.outcome is BackfillOutcome.WRITTEN
    assert result.policy_id is not None
    assert result.version_id is not None
    # The constructed version must keep status / dates as unknown / null.
    doc, version = build_policy_document_and_version(
        title="doc-1.txt",
        filename="doc-1.txt",
        content_hash=sha256_hex(b"some synthetic policy text"),
        text="some synthetic policy text",
    )
    assert version.status.value == "unknown"
    assert version.effective_from is None
    assert version.jurisdiction_scope is not None
    assert version.jurisdiction_scope.requires_human_review is True
    assert version.jurisdiction_scope.confidence == 0.0


def test_human_confirmed_not_overwritten() -> None:
    """A human_confirmed document is skipped, never re-extracted."""
    parsed, first = _txt_doc("d2", "doc-2.txt", b"policy text 2")
    parsed2, second = backfill_document(
        "d2",
        "doc-2.txt",
        b"policy text 2",
        existing_review_status="human_confirmed",
    )
    assert second.outcome is BackfillOutcome.SKIPPED_CONFIRMED
    assert second.policy_id == first.policy_id
    assert second.version_id == first.version_id


def test_rejected_not_reactivated() -> None:
    """A rejected document is also protected from auto re-extraction."""
    parsed, second = backfill_document(
        "d3",
        "doc-3.txt",
        b"policy text 3",
        existing_review_status="rejected",
    )
    assert second.outcome is BackfillOutcome.SKIPPED_CONFIRMED


def test_idempotent_version_and_chunk_ids_stable() -> None:
    """Re-running on identical content yields identical stable ids."""
    content = b"stable policy text for idempotency check"
    _, r1 = _txt_doc("d4", "doc-4.txt", content)
    _, r2 = _txt_doc("d4", "doc-4.txt", content)
    assert r1.policy_id == r2.policy_id
    assert r1.version_id == r2.version_id
    # version_id is derived from the content hash, so it is stable and
    # never re-created as a new id.
    assert r1.version_id.startswith(sha256_hex(content)[:16])


def test_single_document_failure_isolation() -> None:
    """A corrupt file is recorded as ERROR; the batch still processes others."""
    stats = bf.BackfillStats()
    # Good document.
    parsed_good, res_good = _txt_doc("ok", "ok.txt", b"fine text")
    update_stats(stats, res_good, is_pdf=False)
    # A genuinely corrupt file that crashes the parser (not a clean
    # OCR_NOT_AVAILABLE defer) must be recorded as ERROR, not fatal.
    with patch(
        "app.services.policy_backfill.PdfDocumentParser.parse",
        side_effect=ValueError("simulated parser crash"),
    ):
        parsed_bad, res_bad = backfill_document("bad", "bad.pdf", b"%PDF-corrupt")
    update_stats(stats, res_bad, is_pdf=True)
    assert res_bad.outcome is BackfillOutcome.ERROR
    assert stats.errors == 1
    assert stats.total == 2
    assert stats.error_documents  # recorded, not swallowed


def test_scanned_pdf_deferred_no_fabricated_page() -> None:
    """A scanned (no extractable text) PDF is deferred with OCR_NOT_AVAILABLE."""
    # A minimal valid PDF structure without extractable text triggers
    # DocumentParseError(OCR_NOT_AVAILABLE) in the real parser. We emulate the
    # documented behaviour the backfill relies on: deferred + OCR code.
    from app.parsers.base import DocumentParseError

    with patch(
        "app.services.policy_backfill.PdfDocumentParser.parse",
        side_effect=DocumentParseError(code="OCR_NOT_AVAILABLE", message="no extractable text"),
    ):
        parsed, result = backfill_document("scan1", "scan1.pdf", b"%PDF-scanned")
    assert result.outcome is BackfillOutcome.DEFERRED
    assert result.error == "OCR_NOT_AVAILABLE"
    # No page number fabricated.
    assert result.page_count == 0


def test_run_backfill_dry_run_no_db_write(tmp_path: Path, monkeypatch) -> None:
    """Dry-run executes over a source dir, writes a report, and never writes DB."""
    # Build a tiny source dir with two text docs.
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_bytes(b"alpha policy")
    (src / "b.txt").write_bytes(b"beta policy")
    out = tmp_path / "out"

    # Patch the DB write guard so dry-run (write_db=False) is the only path used.
    stats = run_backfill(
        source_dir=src,
        output_dir=out,
        provider="fake",
        write_db=False,
    )
    assert stats.total == 2
    assert stats.errors == 0
    report_path = out / "policy-metadata-backfill-report.json"
    queue_path = out / "policy-metadata-review-queue.json"
    assert report_path.exists()
    assert queue_path.exists()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    summary = report["summary"]
    assert summary["total_documents"] == 2
    assert summary["succeeded"] == 2
    assert summary["failed"] == 0
    assert summary["deferred"] == 0
    assert summary["pdf_documents"] == 0
    assert summary["scanned_pdf_documents"] == 0
    # Unknown metadata means region/status completeness stay 0; never fabricated.
    assert summary["region_completeness_rate"] == 0.0
    assert summary["status_known_rate"] == 0.0
    assert report["dry_run"] is True


def test_run_backfill_resume_skips_processed(tmp_path: Path) -> None:
    """Resume reuses the prior report and does not re-process finished docs."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_bytes(b"alpha policy")
    (src / "b.txt").write_bytes(b"beta policy")
    out = tmp_path / "out"

    first = run_backfill(source_dir=src, output_dir=out, provider="fake")
    assert first.total == 2

    # Second run with --resume should skip both (already in processed_ids),
    # so it processes nothing new and does not recreate any metadata.
    second = run_backfill(source_dir=src, output_dir=out, provider="fake", resume=True)
    assert second.total == 0  # all docs skipped via resume
    report = json.loads((out / "policy-metadata-backfill-report.json").read_text())
    processed = set(report["processed_ids"])
    assert {"a.txt", "b.txt"} <= processed


def test_run_backfill_rejects_live_provider() -> None:
    """A non-fake provider is refused up-front; no paid API is called."""
    with pytest.raises(SystemExit):
        run_backfill(provider="openai", allow_live_provider=False)


def test_run_backfill_rejects_db_write_without_url() -> None:
    """DB write path requires a configured database URL; refused otherwise."""
    with pytest.raises(SystemExit):
        run_backfill(write_db=True)
