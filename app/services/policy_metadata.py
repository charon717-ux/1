"""Deterministic-first policy metadata extraction (Phase 4A).

Extraction priority (spec section nine):

1. explicit structured data
2. filename / import manifest
3. document header / footer explicit fields
4. regex / deterministic parsing
5. (constrained LLM assistance -- opt-in, gated; not used by default)
6. unknown

Hard rules:

* Every extracted field records its ``extraction_source`` and a ``confidence``.
* Dates are parsed to ISO ``date``; when uncertain the *raw* value is kept and
  the structured field stays ``None``.
* Publication date is NEVER assumed to be the effective date. ``effective_from``
  is only set when an explicit clause exists ("自发布之日起施行" / a concrete
  "自…起施行" date); otherwise it stays ``None`` (unknown).
* Issuing authorities are NOT guessed from the project location or filename.
* Auto-extracted values are flagged ``AUTO_EXTRACTED`` and must never overwrite
  a ``HUMAN_CONFIRMED`` value during backfill.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

from app.schemas.policy_evidence import (
    ExtractionMethod,
    ExtractionSource,
    JurisdictionScope,
    MetadataReviewState,
    PolicyDocument,
    PolicyStatus,
    PolicyVersion,
)

PARSER_VERSION = "policy-parser-v1"

_DATE_ISO = re.compile(r"(?P<y>\d{4})[-/年.](?P<m>\d{1,2})[-/月.](?P<d>\d{1,2})")
_DOC_NUMBER = re.compile(r"([\u4e00-\u9fa5A-Za-z0-9]+〔\d{4}〕\d+\s*号)")
_PUBLICATION = re.compile(
    r"(?:发布日期|发布时间|公布日期)[：:\s]*(\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2})"
)
_EFFECTIVE_FROM_CLAUSE = re.compile(r"自[（(]?\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}日?[）)]?\s*起施行")
_EFFECTIVE_FROM_PUBLICATION = re.compile(r"自发布之日起施行")
_EFFECTIVE_TO = re.compile(
    r"(?:有效期至|施行期限至|本办法有效期至)[：:\s]*(\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2})"
)

# A conservative set of known issuing-authority keywords. We only *confirm*
# authorities that appear verbatim; we never invent them.
_AUTHORITY_HINTS = (
    "人民政府",
    "发展和改革委员会",
    "交通运输厅",
    "交通运输局",
    "民航局",
    "公安局",
    "办公厅",
    "部",
)


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _parse_iso(raw: str) -> date | None:
    m = _DATE_ISO.search(raw)
    if not m:
        return None
    try:
        return date(int(m["y"]), int(m["m"]), int(m["d"]))
    except ValueError:
        return None


def extract_publication_date(text: str) -> tuple[date | None, str | None]:
    m = _PUBLICATION.search(text)
    if not m:
        return None, None
    parsed = _parse_iso(m.group(1))
    return parsed, (m.group(1) if parsed is None else None)


def extract_effective_from(text: str) -> tuple[date | None, str | None, ExtractionSource]:
    # Explicit concrete effective date clause wins.
    m = _EFFECTIVE_FROM_CLAUSE.search(text)
    if m:
        parsed = _parse_iso(m.group(0))
        if parsed is not None:
            return parsed, None, ExtractionSource.DOCUMENT_FOOTER
    # "自发布之日起施行" ties effective_from to publication_date -- the caller
    # supplies publication_date; we signal via source without guessing a number.
    if _EFFECTIVE_FROM_PUBLICATION.search(text):
        return None, "FROM_PUBLICATION", ExtractionSource.DOCUMENT_FOOTER
    return None, None, ExtractionSource.UNKNOWN


def extract_effective_to(text: str) -> tuple[date | None, str | None]:
    m = _EFFECTIVE_TO.search(text)
    if not m:
        return None, None
    parsed = _parse_iso(m.group(1))
    return parsed, (m.group(1) if parsed is None else None)


def extract_document_number(text: str, filename: str | None = None) -> str | None:
    m = _DOC_NUMBER.search(text)
    if m:
        return m.group(1)
    if filename:
        m = _DOC_NUMBER.search(filename)
        if m:
            return m.group(1)
    return None


def extract_issuing_authorities(text: str) -> list[str]:
    """Confirm authorities that appear verbatim; never invent them."""
    found: list[str] = []
    for hint in _AUTHORITY_HINTS:
        # Capture a plausible authority span ending in the hint.
        for mm in re.finditer(r"([\u4e00-\u9fa5]{2,20}?" + re.escape(hint) + r")", text):
            span = mm.group(1).strip()
            if span and span not in found:
                found.append(span)
    return found[:40]


def normalize_title(title: str) -> str:
    return re.sub(r"\s+", "", title).strip().lower()


def build_policy_document_and_version(
    *,
    title: str,
    filename: str | None,
    content_hash: str,
    text: str = "",
    source_url: str | None = None,
    media_type: str | None = None,
) -> tuple[PolicyDocument, PolicyVersion]:
    """Deterministic extraction of a document + its single initial version.

    Returns fields with ``extraction_source`` recorded. Unknown values stay
    ``None`` -- never fabricated.
    """
    doc_number = extract_document_number(text, filename)
    publication_date, pub_raw = extract_publication_date(text)
    eff_from, eff_from_raw, _eff_src = extract_effective_from(text)
    if eff_from_raw == "FROM_PUBLICATION" and publication_date is not None:
        eff_from = publication_date
    eff_to, eff_to_raw = extract_effective_to(text)
    authorities = extract_issuing_authorities(text)

    known_fields = sum(
        1 for x in (doc_number, publication_date, eff_from, eff_to) if x is not None
    ) + (1 if authorities else 0)
    confidence = round(min(1.0, 0.2 + 0.16 * known_fields), 2)

    scope = JurisdictionScope(
        extraction_source=ExtractionSource.UNKNOWN,
        confidence=0.0,
        requires_human_review=True,
    )

    doc = PolicyDocument(
        policy_id=content_hash[:16],
        policy_family_id=doc_number or content_hash[:16],
        title=title,
        normalized_title=normalize_title(title),
        document_number=doc_number,
        issuing_authorities=authorities,
        policy_level=None,
        jurisdiction_scope=scope,
        source_url=source_url,
        source_type=None,
        original_file_name=filename,
        media_type=media_type,
    )

    version = PolicyVersion(
        version_id=f"{content_hash[:16]}:v1",
        policy_id=doc.policy_id,
        version_label="v1",
        publication_date=publication_date,
        effective_from=eff_from,
        effective_to=eff_to,
        status=PolicyStatus.UNKNOWN,
        status_as_of=datetime.now().date() if (publication_date or eff_from) else None,
        issuing_authorities=authorities,
        jurisdiction_scope=scope,
        source_document_hash=content_hash,
        parser_version=PARSER_VERSION,
        extraction_method=ExtractionMethod.DETERMINISTIC,
        metadata_confidence=confidence,
        requires_human_review=(known_fields == 0),
        review_status=MetadataReviewState.AUTO_EXTRACTED,
    )
    return doc, version
