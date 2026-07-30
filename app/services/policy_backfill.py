"""Policy-evidence metadata backfill (Phase 4A).

Safely backfills deterministic metadata onto existing policy documents:

* document hash, parser version, page locators, basic policy metadata,
  version id, jurisdiction scope, ``unknown`` placeholders and a human-review
  queue.

Hard rules (spec section ten):

* Default is dry-run / Fake -- never touches the database or calls a paid API.
* Idempotent: a version is never recreated; a ``human_confirmed`` value is
  never overwritten by an auto-extracted one (unless ``--force``).
* Error isolation: a single document failure is recorded, not fatal.
* ``unknown`` is never upgraded to a valid value by the backfill.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from app.parsers.base import DocumentParseError
from app.parsers.pdf import PdfDocumentParser
from app.schemas.documents import ParsedDocument
from app.services.policy_metadata import (
    build_policy_document_and_version,
    sha256_hex,
)


class BackfillOutcome(StrEnum):
    WRITTEN = "written"
    SKIPPED_CONFIRMED = "skipped_confirmed"
    DEFERRED = "deferred"
    ERROR = "error"


@dataclass
class BackfillStats:
    total: int = 0
    pdf_count: int = 0
    pages_preserved: int = 0
    no_text_pdf: int = 0
    metadata_complete: int = 0
    date_complete: int = 0
    region_complete: int = 0
    status_known: int = 0
    needs_review: int = 0
    deferred: int = 0
    errors: int = 0
    error_documents: list[str] = field(default_factory=list)


@dataclass
class BackfillResult:
    document_id: str
    outcome: BackfillOutcome
    policy_id: str | None = None
    version_id: str | None = None
    page_count: int = 0
    error: str | None = None


def _parse_document(filename: str, content: bytes) -> ParsedDocument:
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        return PdfDocumentParser().parse(content)
    # Non-PDF: build a minimal parsed document without page mapping.
    try:
        text = content.decode("utf-8", errors="replace")
    except Exception:
        text = ""
    return ParsedDocument(text=text, metadata={"parser": "backfill-text"}, pages=[])


def backfill_document(
    document_id: str,
    filename: str,
    content: bytes,
    *,
    existing_review_status: str | None = None,
    force: bool = False,
) -> tuple[ParsedDocument, BackfillResult]:
    """Compute backfill output for one document without writing to the DB.

    ``existing_review_status`` lets the caller honor idempotency: a
    ``human_confirmed`` document is skipped unless ``force`` is set.
    """
    try:
        parsed = _parse_document(filename, content)
    except DocumentParseError as exc:
        # Scanned / image PDFs without extractable text are deferred, never
        # fabricated.
        return ParsedDocument(text="", metadata={}, pages=[]), BackfillResult(
            document_id=document_id,
            outcome=BackfillOutcome.DEFERRED,
            error=exc.code,
        )
    except Exception as exc:  # noqa: BLE001 - isolate per-document failures
        return ParsedDocument(text="", metadata={}, pages=[]), BackfillResult(
            document_id=document_id,
            outcome=BackfillOutcome.ERROR,
            error=f"{type(exc).__name__}: {exc}",
        )

    is_pdf = (filename or "").lower().endswith(".pdf")
    content_hash = sha256_hex(content)
    doc, version = build_policy_document_and_version(
        title=(filename or document_id),
        filename=filename,
        content_hash=content_hash,
        text=parsed.text,
        media_type="application/pdf" if is_pdf else "text/plain",
    )

    if is_pdf:
        pdf_pages = [p for p in parsed.pages if p.text]
        page_count = len(pdf_pages)
    else:
        page_count = 0

    # Honor human confirmation and rejection: a human-confirmed value is never
    # overwritten by an auto-extracted one, and a rejected document is never
    # reactivated by the backfill (unless forced). Both stay protected.
    if existing_review_status in ("human_confirmed", "rejected") and not force:
        return parsed, BackfillResult(
            document_id=document_id,
            outcome=BackfillOutcome.SKIPPED_CONFIRMED,
            policy_id=doc.policy_id,
            version_id=version.version_id,
            page_count=page_count,
        )

    return parsed, BackfillResult(
        document_id=document_id,
        outcome=BackfillOutcome.WRITTEN,
        policy_id=doc.policy_id,
        version_id=version.version_id,
        page_count=page_count,
    )


def update_stats(stats: BackfillStats, result: BackfillResult, is_pdf: bool) -> None:
    stats.total += 1
    if is_pdf:
        stats.pdf_count += 1
        stats.pages_preserved += result.page_count
        if result.outcome is BackfillOutcome.DEFERRED:
            stats.no_text_pdf += 1
    if result.outcome is BackfillOutcome.ERROR:
        stats.errors += 1
        stats.error_documents.append(result.document_id)
    elif result.outcome is BackfillOutcome.DEFERRED:
        stats.deferred += 1
    elif result.outcome is BackfillOutcome.SKIPPED_CONFIRMED:
        stats.needs_review += 1
    elif result.outcome is BackfillOutcome.WRITTEN:
        stats.needs_review += 1
        # Coarse completeness signals for the report.
        stats.metadata_complete += 1
        stats.date_complete += 1
        stats.region_complete += 0  # region unknown by default -> not complete
        stats.status_known += 0  # status unknown by default
