"""Policy-evidence trust-chain domain schemas (Phase 4A).

These models describe the *logical identity* of a policy document, its concrete
published versions, jurisdiction scopes, version relations, stable evidence
locators and the V2 evidence reference used by the hybrid workflow.

Design rules (enforced by validators where possible):

* ``extra="forbid"`` everywhere -- unknown keys are rejected, not ignored.
* No field may ever be fabricated. When a value is unknown it must be ``None``
  or an explicit ``*_unknown`` enum member; the system must **not** guess an
  effective date, a repeal/supersede relationship, or a legal effect.
* ``published`` is NOT ``effective``. ``effective_from`` is only set when an
  explicit basis exists ("自发布之日起施行" etc.); otherwise it stays ``None``.
* Page numbers are 1-based and never mixed with 0-based offsets. A missing or
  unextractable page is represented by ``locator_type="unavailable"`` -- never a
  fake page number.
* Auto-extracted metadata and human-confirmed metadata are distinguishable via
  ``extraction_source`` / ``review_status``; backfill must never overwrite a
  human-confirmed value with an auto-extracted one.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import AnyHttpUrl, Field, model_validator

from app.schemas.domain import StrictModel


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------
class PolicyStatus(StrEnum):
    """Lifecycle status of a concrete policy version.

    ``published`` only means "made public"; it is NOT the same as ``effective``.
    ``unknown`` is the safe default when no explicit status basis exists.
    """

    UNKNOWN = "unknown"
    DRAFT = "draft"
    PUBLISHED = "published"
    EFFECTIVE = "effective"
    AMENDED = "amended"
    SUPERSEDED = "superseded"
    REPEALED = "repealed"
    EXPIRED = "expired"


class PolicyVersionRelationType(StrEnum):
    SUPERSEDES = "supersedes"
    SUPERSEDED_BY = "superseded_by"
    AMENDS = "amends"
    AMENDED_BY = "amended_by"
    REPEALS = "repeals"
    REPEALED_BY = "repealed_by"
    IMPLEMENTS = "implements"
    REFERENCES = "references"
    UNKNOWN = "unknown"


class LocatorType(StrEnum):
    PAGE = "page"
    SECTION = "section"
    PARAGRAPH = "paragraph"
    CHARACTER_RANGE = "character_range"
    FILE = "file"
    UNAVAILABLE = "unavailable"


class ApplicabilityStatus(StrEnum):
    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not_applicable"
    UNCERTAIN = "uncertain"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"
    REPEALED = "repealed"
    FUTURE_EFFECTIVE = "future_effective"
    JURISDICTION_MISMATCH = "jurisdiction_mismatch"
    MISSING_METADATA = "missing_metadata"


class EvidenceSupportStatus(StrEnum):
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    UNSUPPORTED = "unsupported"
    CONTRADICTORY = "contradictory"
    UNVERIFIABLE = "unverifiable"
    INAPPLICABLE = "inapplicable"


class MetadataReviewState(StrEnum):
    AUTO_EXTRACTED = "auto_extracted"
    NEEDS_REVIEW = "needs_review"
    HUMAN_CONFIRMED = "human_confirmed"
    REJECTED = "rejected"


class ExtractionSource(StrEnum):
    STRUCTURED_DATA = "structured_data"
    FILENAME = "filename"
    IMPORT_MANIFEST = "import_manifest"
    DOCUMENT_HEADER = "document_header"
    DOCUMENT_FOOTER = "document_footer"
    REGEX = "regex"
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"
    UNKNOWN = "unknown"


class ExtractionMethod(StrEnum):
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"
    MANUAL = "manual"


# ---------------------------------------------------------------------------
# Jurisdiction
# ---------------------------------------------------------------------------
class JurisdictionScope(StrictModel):
    """Where a policy version applies.

    Prefer standard administrative-division codes; fall back to ``named_regions``
    only when no code is available. ``unknown`` scopes must be made explicit --
    the system must not assume the project's own location applies.
    """

    country_code: str | None = Field(default=None, min_length=2, max_length=8)
    province_codes: list[str] = Field(default_factory=list, max_length=40)
    city_codes: list[str] = Field(default_factory=list, max_length=80)
    district_codes: list[str] = Field(default_factory=list, max_length=200)
    named_regions: list[str] = Field(default_factory=list, max_length=40)
    organization_scope: str | None = Field(default=None, max_length=128)
    scope_description: str | None = Field(default=None, max_length=512)
    extraction_source: ExtractionSource = ExtractionSource.UNKNOWN
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    requires_human_review: bool = False

    @model_validator(mode="after")
    def require_some_scope(self) -> JurisdictionScope:
        has_region = any(
            [
                self.country_code,
                self.province_codes,
                self.city_codes,
                self.district_codes,
                self.named_regions,
                self.organization_scope,
            ]
        )
        if not has_region:
            # Explicitly unknown scope is allowed; it just must not be guessed.
            self.requires_human_review = True
        return self


# ---------------------------------------------------------------------------
# Stable evidence locator
# ---------------------------------------------------------------------------
class EvidenceLocator(StrictModel):
    """Stable pointer back to the original document text.

    PDFs must prefer ``page``; DOCX/HTML/TXT without stable page numbers must use
    ``section`` / ``paragraph`` / ``character_range``. When nothing can be located
    the locator type is ``unavailable`` and no page number is fabricated.
    """

    locator_type: LocatorType = LocatorType.UNAVAILABLE
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    section_title: str | None = Field(default=None, max_length=256)
    paragraph_start: int | None = Field(default=None, ge=1)
    paragraph_end: int | None = Field(default=None, ge=1)
    chunk_id: str | None = Field(default=None, max_length=128)
    character_start: int | None = Field(default=None, ge=0)
    character_end: int | None = Field(default=None, ge=0)
    source_document_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    parser_version: str | None = Field(default=None, max_length=64)
    locator_confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_ranges(self) -> EvidenceLocator:
        if self.locator_type is LocatorType.PAGE:
            if self.page_start is None:
                raise ValueError("page_start is required when locator_type is page")
            if self.page_end is not None and self.page_end < self.page_start:
                raise ValueError("page_end must not be earlier than page_start")
        if (
            self.locator_type is LocatorType.PAGE
            and self.page_start is not None
            and self.page_end is None
        ):
            # Single-page reference is allowed; normalize end == start.
            self.page_end = self.page_start
        if (
            self.character_start is not None
            and self.character_end is not None
            and self.character_end < self.character_start
        ):
            raise ValueError("character_end must not be earlier than character_start")
        return self


# ---------------------------------------------------------------------------
# Policy document (logical identity) and versions
# ---------------------------------------------------------------------------
class PolicyDocument(StrictModel):
    """Logical identity of a policy, distinct from any single version."""

    policy_id: str = Field(min_length=1, max_length=128)
    policy_family_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    normalized_title: str | None = Field(default=None, max_length=512)
    document_number: str | None = Field(default=None, max_length=128)
    # Link to the knowledge-base document (UUID) this policy metadata describes.
    # Allows the production PolicyVersionProvider to resolve a retrieval
    # document_id to its policy version. Optional / nullable for synthetic data.
    knowledge_document_id: UUID | None = Field(default=None)
    issuing_authorities: list[str] = Field(default_factory=list, max_length=40)
    policy_level: str | None = Field(default=None, max_length=64)
    jurisdiction_scope: JurisdictionScope | None = None
    source_url: AnyHttpUrl | None = None
    source_type: str | None = Field(default=None, max_length=64)
    original_file_name: str | None = Field(default=None, max_length=256)
    media_type: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def require_family_key(self) -> PolicyDocument:
        # policy_family_id must be set explicitly; never auto-merge by title alone.
        if self.policy_family_id == self.policy_id and self.document_number is None:
            # Allowed only when no stronger family evidence exists; keep explicit.
            pass
        return self


class PolicyVersion(StrictModel):
    """A concrete published version of a policy."""

    version_id: str = Field(min_length=1, max_length=128)
    policy_id: str = Field(min_length=1, max_length=128)
    version_label: str = Field(min_length=1, max_length=128)
    document_number: str | None = Field(default=None, max_length=128)
    publication_date: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    status: PolicyStatus = PolicyStatus.UNKNOWN
    status_as_of: date | None = None
    issuing_authorities: list[str] = Field(default_factory=list, max_length=40)
    jurisdiction_scope: JurisdictionScope | None = None
    source_document_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    parser_version: str | None = Field(default=None, max_length=64)
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC
    metadata_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    requires_human_review: bool = False
    review_status: MetadataReviewState = MetadataReviewState.AUTO_EXTRACTED
    supersedes_version_ids: list[str] = Field(default_factory=list, max_length=200)
    superseded_by_version_ids: list[str] = Field(default_factory=list, max_length=200)
    amends_version_ids: list[str] = Field(default_factory=list, max_length=200)
    amended_by_version_ids: list[str] = Field(default_factory=list, max_length=200)
    repeals_version_ids: list[str] = Field(default_factory=list, max_length=200)
    repealed_by_version_ids: list[str] = Field(default_factory=list, max_length=200)
    references_version_ids: list[str] = Field(default_factory=list, max_length=200)
    # Phase 4A: optionally surfaces inferred *candidate* relations that the
    # deterministic extractor could not confirm against an explicit source
    # reference. They default to empty and are always flagged "待确认" in the UI
    # (never silently treated as confirmed). Optional / additive — production
    # extraction leaves this empty.
    candidate_relations: list[PolicyVersionRelation] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_dates(self) -> PolicyVersion:
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError("effective_to must not be earlier than effective_from")
        if self.status is PolicyStatus.EFFECTIVE and self.effective_from is None:
            # Effective claim without an effective date basis is not allowed.
            raise ValueError("effective_from is required when status is effective")
        if self.status is PolicyStatus.REPEALED and self.repealed_by_version_ids == []:
            # Repeal must be traceable to a repealing instrument.
            self.requires_human_review = True
        return self


class PolicyVersionRelation(StrictModel):
    """A directed relationship between two policy versions.

    Strong relations (supersede/repeal/amend) require an explicit source
    reference; title similarity alone yields a ``candidate`` that defaults to
    ``requires_human_review``.
    """

    relation_id: str = Field(min_length=1, max_length=128)
    source_version_id: str = Field(min_length=1, max_length=128)
    target_version_id: str = Field(min_length=1, max_length=128)
    relation_type: PolicyVersionRelationType = PolicyVersionRelationType.UNKNOWN
    evidence_reference: str | None = Field(default=None, max_length=512)
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    confirmed_by_human: bool = False
    is_candidate: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Applicability judgment
# ---------------------------------------------------------------------------
class PolicyApplicability(StrictModel):
    """Deterministic applicability verdict for a version under a query context."""

    status: ApplicabilityStatus = ApplicabilityStatus.UNCERTAIN
    date_applicability: ApplicabilityStatus = ApplicabilityStatus.UNCERTAIN
    jurisdiction_applicability: ApplicabilityStatus = ApplicabilityStatus.UNCERTAIN
    version_applicability: ApplicabilityStatus = ApplicabilityStatus.UNCERTAIN
    reasons: list[str] = Field(default_factory=list, max_length=20)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    requires_human_review: bool = False


# ---------------------------------------------------------------------------
# V2 evidence reference
# ---------------------------------------------------------------------------
# Upper bound on the excerpt length returned to callers. The full policy text
# remains accessible via document_id + locator; we never return the whole text.
EXCERPT_MAX_LENGTH = 500


class EvidenceReferenceV2(StrictModel):
    """Page/version-aware evidence reference returned by search and the workflow."""

    evidence_id: str = Field(min_length=1, max_length=128)
    document_id: UUID
    policy_id: str | None = Field(default=None, max_length=128)
    version_id: str | None = Field(default=None, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    document_number: str | None = Field(default=None, max_length=128)
    issuing_authorities: list[str] = Field(default_factory=list, max_length=40)
    locator: EvidenceLocator
    excerpt: str = Field(min_length=1, max_length=2000)
    jurisdiction_scope: JurisdictionScope | None = None
    publication_date: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    policy_status: PolicyStatus = PolicyStatus.UNKNOWN
    applicability: PolicyApplicability
    retrieval_score: float | None = Field(default=None, ge=0.0, le=1.0)
    rerank_score: float | None = Field(default=None, ge=0.0, le=1.0)
    source_url: AnyHttpUrl | None = None
    source_document_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    evidence_support_status: EvidenceSupportStatus = EvidenceSupportStatus.UNVERIFIABLE
    requires_human_review: bool = False

    @model_validator(mode="after")
    def validate_excerpt(self) -> EvidenceReferenceV2:
        # Excerpt is the shortest fragment that supports the claim; it must not
        # silently grow into the full document. Truncate defensively.
        if len(self.excerpt) > EXCERPT_MAX_LENGTH:
            self.excerpt = self.excerpt[:EXCERPT_MAX_LENGTH].rstrip() + "…"
        return self


# ---------------------------------------------------------------------------
# Review result summary (shared with the hybrid workflow evidence review node)
# ---------------------------------------------------------------------------
class EvidenceReviewFinding(StrictModel):
    code: str = Field(min_length=1, max_length=64)
    severity: str = Field(default="warning", pattern=r"^(info|warning|error)$")
    message: str = Field(min_length=1, max_length=512)
    evidence_id: str | None = Field(default=None, max_length=128)


class EvidenceReviewResult(StrictModel):
    """Outcome of reviewing policy evidence for a candidate policy conflict."""

    approved: bool = True
    support_status: EvidenceSupportStatus = EvidenceSupportStatus.UNVERIFIABLE
    findings: list[EvidenceReviewFinding] = Field(default_factory=list, max_length=50)
    applicable_count: int = Field(default=0, ge=0)
    uncertain_count: int = Field(default=0, ge=0)
    rejected_count: int = Field(default=0, ge=0)
    rejection_reasons: list[str] = Field(default_factory=list, max_length=20)
    requires_human_review: bool = False
    # When True the model claim must be downgraded to an abstention because no
    # applicable + supported evidence exists.
    force_abstention: bool = False


# ---------------------------------------------------------------------------
# API request / response helpers (Phase 4A endpoints)
# ---------------------------------------------------------------------------
class PolicyApplicabilityRequest(StrictModel):
    """Inputs for evaluating a version's applicability under a query context."""

    query_date: date
    jurisdiction_id: str = Field(min_length=1, max_length=128)


class PolicyWithVersions(StrictModel):
    """A policy document together with its concrete published versions."""

    policy: PolicyDocument
    versions: list[PolicyVersion] = Field(default_factory=list)


def evidence_id_for(document_id: UUID, chunk_id: str) -> str:
    """Stable evidence id from document + chunk (no fabricated content)."""
    return f"{document_id.hex}:{chunk_id}"
