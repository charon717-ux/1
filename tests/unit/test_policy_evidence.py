from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.parsers.base import DocumentParseError
from app.parsers.pdf import PdfDocumentParser
from app.retrieval.chunking import DeterministicTextChunker
from app.schemas.documents import ParsedPage
from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    EvidenceLocator,
    EvidenceReferenceV2,
    JurisdictionScope,
    LocatorType,
    PolicyApplicability,
    PolicyStatus,
    PolicyVersion,
    evidence_id_for,
)
from app.services.policy_applicability import (
    QueryContext,
    evaluate_version_applicability,
    select_applicable_version,
)
from app.services.policy_metadata import (
    build_policy_document_and_version,
    extract_document_number,
    extract_effective_from,
    extract_publication_date,
    sha256_hex,
)

PDF_DIR = Path("data/public/policies/raw")


# ---------------------------------------------------------------------------
# EvidenceLocator
# ---------------------------------------------------------------------------
def test_locator_page_requires_start():
    with pytest.raises(ValueError):
        EvidenceLocator(locator_type=LocatorType.PAGE)


def test_locator_page_normalizes_end_to_start():
    loc = EvidenceLocator(locator_type=LocatorType.PAGE, page_start=3)
    assert loc.page_end == 3


def test_locator_page_end_before_start_rejected():
    with pytest.raises(ValueError):
        EvidenceLocator(locator_type=LocatorType.PAGE, page_start=5, page_end=2)


def test_locator_unavailable_default():
    loc = EvidenceLocator()
    assert loc.locator_type is LocatorType.UNAVAILABLE
    assert loc.page_start is None


# ---------------------------------------------------------------------------
# EvidenceReferenceV2
# ---------------------------------------------------------------------------
def test_evidence_reference_excerpt_truncated():
    import uuid

    ref = EvidenceReferenceV2(
        evidence_id="e1",
        document_id=uuid.uuid4(),
        title="测试政策",
        locator=EvidenceLocator(locator_type=LocatorType.PAGE, page_start=1, page_end=1),
        excerpt="x" * 600,
        applicability=PolicyApplicability(),  # type: ignore[call-arg]
    )
    assert len(ref.excerpt) <= 501
    assert ref.excerpt.endswith("…")


def test_evidence_id_for_stable():
    import uuid

    doc_id = uuid.uuid4()
    assert evidence_id_for(doc_id, "c001") == f"{doc_id.hex}:c001"


# ---------------------------------------------------------------------------
# PolicyVersion validators
# ---------------------------------------------------------------------------
def test_version_effective_requires_effective_from():
    with pytest.raises(ValueError):
        PolicyVersion(
            version_id="v1",
            policy_id="p1",
            version_label="v1",
            status=PolicyStatus.EFFECTIVE,
        )


def test_version_effective_to_not_before_from():
    with pytest.raises(ValueError):
        PolicyVersion(
            version_id="v1",
            policy_id="p1",
            version_label="v1",
            effective_from=date(2020, 1, 1),
            effective_to=date(2019, 1, 1),
        )


def test_version_repealed_without_source_flags_review():
    v = PolicyVersion(
        version_id="v1",
        policy_id="p1",
        version_label="v1",
        status=PolicyStatus.REPEALED,
        repealed_by_version_ids=[],
    )
    assert v.requires_human_review is True


# ---------------------------------------------------------------------------
# JurisdictionScope
# ---------------------------------------------------------------------------
def test_jurisdiction_empty_requires_review():
    scope = JurisdictionScope()
    assert scope.requires_human_review is True


# ---------------------------------------------------------------------------
# Applicability service
# ---------------------------------------------------------------------------
def _national_version(version_id: str = "v1", **kwargs) -> PolicyVersion:
    return PolicyVersion(
        version_id=version_id,
        policy_id="p1",
        version_label="v1",
        jurisdiction_scope=JurisdictionScope(country_code="CN"),
        **kwargs,
    )


def test_applicability_future_effective():
    v = _national_version(effective_from=date(2030, 1, 1), status=PolicyStatus.UNKNOWN)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.FUTURE_EFFECTIVE


def test_applicability_expired():
    v = _national_version(
        effective_from=date(2010, 1, 1), effective_to=date(2020, 1, 1), status=PolicyStatus.UNKNOWN
    )
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.EXPIRED


def test_applicability_unknown_date_is_uncertain():
    v = _national_version(status=PolicyStatus.UNKNOWN)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.UNCERTAIN


def test_applicability_repealed():
    v = _national_version(status=PolicyStatus.REPEALED)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.REPEALED


def test_applicability_jurisdiction_mismatch():
    v = PolicyVersion(
        version_id="v1",
        policy_id="p1",
        version_label="v1",
        jurisdiction_scope=JurisdictionScope(country_code="US"),
    )
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.JURISDICTION_MISMATCH


def test_applicability_applicable():
    v = _national_version(effective_from=date(2010, 1, 1), status=PolicyStatus.UNKNOWN)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    res = evaluate_version_applicability(v, ctx)
    assert res.status is ApplicabilityStatus.APPLICABLE


def test_select_single_version():
    v = _national_version(effective_from=date(2010, 1, 1), status=PolicyStatus.UNKNOWN)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    sel = select_applicable_version([v], ctx)
    assert sel.status is ApplicabilityStatus.APPLICABLE
    assert sel.selected is v


def test_select_multiple_versions_requires_review():
    v1 = _national_version(effective_from=date(2010, 1, 1), status=PolicyStatus.UNKNOWN)
    v2 = _national_version(
        version_id="v2", effective_from=date(2015, 1, 1), status=PolicyStatus.UNKNOWN
    )
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    sel = select_applicable_version([v1, v2], ctx)
    assert sel.status is ApplicabilityStatus.UNCERTAIN
    assert len(sel.candidates) == 2


def test_select_none_applicable_reports_reason():
    v = _national_version(status=PolicyStatus.REPEALED)
    ctx = QueryContext(query_date=date(2025, 1, 1), country_codes={"CN"})
    sel = select_applicable_version([v], ctx)
    assert sel.status is ApplicabilityStatus.REPEALED


# ---------------------------------------------------------------------------
# Metadata extraction (no fabrication)
# ---------------------------------------------------------------------------
def test_sha256_deterministic():
    assert sha256_hex(b"abc") == sha256_hex(b"abc")
    assert len(sha256_hex(b"abc")) == 64


def test_publication_date_extraction():
    text = "发布日期：2023-05-12 其他内容"
    d, raw = extract_publication_date(text)
    assert d == date(2023, 5, 12)
    assert raw is None


def test_effective_from_from_publication_clause():
    text = "本办法自发布之日起施行。"
    eff_from, raw, src = extract_effective_from(text)
    assert raw == "FROM_PUBLICATION"
    assert eff_from is None  # not fabricated; caller supplies publication_date


def test_effective_from_concrete_clause():
    text = "自2024年1月1日起施行"
    eff_from, raw, src = extract_effective_from(text)
    assert eff_from == date(2024, 1, 1)


def test_document_number_extraction():
    assert extract_document_number("民航规〔2023〕5号 内容") == "民航规〔2023〕5号"


def test_build_version_does_not_fabricate_effective():
    doc, version = build_policy_document_and_version(
        title="测试政策",
        filename="test.pdf",
        content_hash=sha256_hex(b"x"),
        text="发布日期：2023-05-12",
    )
    # Publication date parsed, but effective_from stays unknown unless a clause exists.
    assert version.publication_date == date(2023, 5, 12)
    assert version.effective_from is None
    assert version.status is PolicyStatus.UNKNOWN


def test_build_version_no_number_is_unknown_family():
    doc, version = build_policy_document_and_version(
        title="测试政策", filename="test.pdf", content_hash=sha256_hex(b"y")
    )
    assert doc.document_number is None
    assert version.requires_human_review is True


# ---------------------------------------------------------------------------
# Chunker page mapping
# ---------------------------------------------------------------------------
def test_chunker_maps_pages():
    text = "第一章内容。" + "第二段较长文本用于分块。" * 20
    pages = [
        ParsedPage(page_number=1, start_char=0, end_char=10, text=text[:10]),
        ParsedPage(page_number=2, start_char=10, end_char=len(text), text=text[10:]),
    ]
    chunks = DeterministicTextChunker(max_chars=40, overlap_chars=0).split(text, pages=pages)
    assert chunks
    for c in chunks:
        assert c.page_start is not None and c.page_end is not None


def test_chunker_no_pages_gives_none():
    chunks = DeterministicTextChunker().split("hello world this is a test of chunking logic")
    assert all(c.page_start is None for c in chunks)


# ---------------------------------------------------------------------------
# PDF parser (real fixture)
# ---------------------------------------------------------------------------
def test_pdf_parser_produces_page_offsets():
    path = PDF_DIR / "ccar-92-2024.pdf"
    if not path.exists():
        pytest.skip("PDF fixture not present")
    data = path.read_bytes()
    parsed = PdfDocumentParser().parse(data)
    assert parsed.pages
    # First page must start at character 0.
    assert parsed.pages[0].start_char == 0
    # Offsets must be contiguous and increasing.
    for prev, cur in zip(parsed.pages[:-1], parsed.pages[1:], strict=True):
        assert cur.start_char == prev.end_char + len("\n\n")
    assert parsed.metadata.get("page_aware") is True


def test_pdf_parser_empty_raises():
    with pytest.raises(DocumentParseError):
        PdfDocumentParser().parse(b"%PDF-1.4\ninvalid")
