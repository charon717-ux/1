"""Deterministic policy-applicability service (Phase 4A).

Given a policy version and a query context (date + jurisdiction), this service
decides whether the version is applicable. It is deliberately *not* a legal
opinion engine:

* Unknown metadata yields ``uncertain`` -- never a silent ``applicable``.
* A future effective date yields ``future_effective``, an elapsed ``effective_to``
  yields ``expired``; an explicit ``repealed`` yields ``repealed``.
* Jurisdiction mismatch yields ``jurisdiction_mismatch``; an unknown scope yields
  ``uncertain`` and flags ``requires_human_review``.
* When more than one version could apply, the caller is told to escalate to a
  human instead of guessing "latest upload == latest valid".

All thresholds and rules are explicit and testable. No model is involved.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    JurisdictionScope,
    PolicyApplicability,
    PolicyStatus,
    PolicyVersion,
)


@dataclass(frozen=True)
class QueryContext:
    query_date: date
    # Administrative-division / organization codes the *query* is scoped to.
    country_codes: set[str] = field(default_factory=set)
    province_codes: set[str] = field(default_factory=set)
    city_codes: set[str] = field(default_factory=set)
    district_codes: set[str] = field(default_factory=set)
    named_regions: set[str] = field(default_factory=set)
    organization_scope: str | None = None


#: Known knowledge-corpus jurisdiction slugs mapped to cumulative GB
#: administrative-division codes. The corpus and requirement drafts identify
#: regions by slug (``jinan``, ``national``, ``beijing`` ...), while
#: applicability matching uses GB codes; this lookup bridges the two so a
#: jinan-scoped policy applies to a ``jinan`` requirement without guessing.
#: Unlisted slugs fall through to the legacy hyphen-split behaviour (the scope
#: will not match and the evidence is flagged for review -- honest, not wrong).
_JURISDICTION_SLUG_CODES: dict[str, str] = {
    "national": "CN",
    "shandong": "CN-37",
    "jinan": "CN-37-3701",
    "beijing": "CN-11-1101",
    "tianjin-bonded": "CN-12-1201",
    "shanghai": "CN-31-3101",
    "chongqing": "CN-50-5001",
    "guangdong": "CN-44",
    "guangzhou": "CN-44-4401",
    "zhanjiang": "CN-44-4408",
    "zhongshan": "CN-44-4420",
    "guizhou": "CN-52",
    "hubei": "CN-42",
    "henan": "CN-41",
    "changzhou": "CN-32-3204",
    "harbin": "CN-23-2301",
    "wuhu": "CN-34-3402",
}


def query_context_from_jurisdiction_id(jurisdiction_id: str, query_date: date) -> QueryContext:
    """Build a :class:`QueryContext` from a jurisdiction identifier.

    ``jurisdiction_id`` is either a known corpus slug (``jinan``, ``national``
    ...) mapped via :data:`_JURISDICTION_SLUG_CODES`, or a hyphen-delimited GB
    code. Convention (cumulative codes): ``"CN"`` -> country ``CN``;
    ``"CN-BJ"`` -> country ``CN`` + province ``CN-BJ``;
    ``"CN-BJ-HD"`` -> country ``CN`` + province ``CN-BJ`` + city ``CN-BJ-HD``.
    This lets a province-scoped policy match both province-level and
    city-level queries without guessing.
    """
    normalized = _JURISDICTION_SLUG_CODES.get(jurisdiction_id, jurisdiction_id)
    parts = [p for p in normalized.split("-") if p]
    ctx = QueryContext(query_date=query_date)
    if not parts:
        return ctx
    ctx.country_codes.add(parts[0])
    if len(parts) >= 2:
        ctx.province_codes.add("-".join(parts[:2]))
    if len(parts) >= 3:
        ctx.city_codes.add("-".join(parts[:3]))
    if len(parts) >= 4:
        ctx.district_codes.add("-".join(parts[:4]))
    return ctx


def _jurisdiction_status(scope: JurisdictionScope | None, ctx: QueryContext) -> ApplicabilityStatus:
    if scope is None:
        return ApplicabilityStatus.UNCERTAIN
    has_explicit = any(
        [
            scope.country_code,
            scope.province_codes,
            scope.city_codes,
            scope.district_codes,
            scope.named_regions,
            scope.organization_scope,
        ]
    )
    if not has_explicit:
        # Unknown scope: we cannot confirm a match, but we also must not assume
        # the project's own location applies.
        return ApplicabilityStatus.UNCERTAIN

    # Organization-scoped documents only match the same organization.
    if scope.organization_scope:
        if ctx.organization_scope and scope.organization_scope == ctx.organization_scope:
            return ApplicabilityStatus.APPLICABLE
        return ApplicabilityStatus.JURISDICTION_MISMATCH

    # A national instrument (country set, no finer restriction) applies within
    # that country.
    if scope.country_code and not (
        scope.province_codes or scope.city_codes or scope.district_codes
    ):
        if not scope.country_code or scope.country_code in ctx.country_codes:
            return ApplicabilityStatus.APPLICABLE
        return ApplicabilityStatus.JURISDICTION_MISMATCH

    overlaps = any(
        [
            scope.province_codes and bool(set(scope.province_codes) & ctx.province_codes),
            scope.city_codes and bool(set(scope.city_codes) & ctx.city_codes),
            scope.district_codes and bool(set(scope.district_codes) & ctx.district_codes),
            scope.named_regions and bool(set(scope.named_regions) & ctx.named_regions),
            scope.country_code and scope.country_code in ctx.country_codes,
        ]
    )
    return ApplicabilityStatus.APPLICABLE if overlaps else ApplicabilityStatus.JURISDICTION_MISMATCH


def _date_status(version: PolicyVersion, ctx: QueryContext) -> ApplicabilityStatus:
    start = version.effective_from
    end = version.effective_to
    if start is None and end is None:
        return ApplicabilityStatus.UNCERTAIN
    if start is not None and ctx.query_date < start:
        return ApplicabilityStatus.FUTURE_EFFECTIVE
    if end is not None and ctx.query_date > end:
        return ApplicabilityStatus.EXPIRED
    if start is None and end is not None:
        # Effective-from unknown: cannot confirm it had already started.
        return ApplicabilityStatus.UNCERTAIN
    return ApplicabilityStatus.APPLICABLE


def _version_status(version: PolicyVersion) -> ApplicabilityStatus:
    if version.status is PolicyStatus.REPEALED:
        return ApplicabilityStatus.REPEALED
    if version.status is PolicyStatus.SUPERSEDED:
        return ApplicabilityStatus.SUPERSEDED
    if version.status is PolicyStatus.UNKNOWN:
        return ApplicabilityStatus.UNCERTAIN
    # PUBLISHED/EFFECTIVE/AMENDED/EXPIRED/DRAFT: date dimension decides; treat
    # the version axis as "potentially applicable" unless explicitly invalid.
    return ApplicabilityStatus.APPLICABLE


def evaluate_version_applicability(
    version: PolicyVersion, ctx: QueryContext
) -> PolicyApplicability:
    """Evaluate a single version under the query context."""
    reasons: list[str] = []
    date_app = _date_status(version, ctx)
    juris_app = _jurisdiction_status(version.jurisdiction_scope, ctx)
    ver_app = _version_status(version)

    if date_app is ApplicabilityStatus.FUTURE_EFFECTIVE:
        reasons.append("query date is before the version effective_from")
    elif date_app is ApplicabilityStatus.EXPIRED:
        reasons.append("query date is after the version effective_to")
    elif date_app is ApplicabilityStatus.UNCERTAIN:
        reasons.append("effective date range is unknown")
    if juris_app is ApplicabilityStatus.JURISDICTION_MISMATCH:
        reasons.append("jurisdiction scope does not match the query jurisdiction")
    elif juris_app is ApplicabilityStatus.UNCERTAIN:
        reasons.append("jurisdiction scope is unknown")
    if ver_app is ApplicabilityStatus.REPEALED:
        reasons.append("version is explicitly repealed")
    elif ver_app is ApplicabilityStatus.SUPERSEDED:
        reasons.append("version is explicitly superseded")

    # Combine dimensions. Hard negatives win; uncertainty propagates.
    if juris_app is ApplicabilityStatus.JURISDICTION_MISMATCH:
        overall = ApplicabilityStatus.JURISDICTION_MISMATCH
    elif ver_app is ApplicabilityStatus.REPEALED:
        overall = ApplicabilityStatus.REPEALED
    elif ver_app is ApplicabilityStatus.SUPERSEDED:
        overall = ApplicabilityStatus.SUPERSEDED
    elif date_app is ApplicabilityStatus.FUTURE_EFFECTIVE:
        overall = ApplicabilityStatus.FUTURE_EFFECTIVE
    elif date_app is ApplicabilityStatus.EXPIRED:
        overall = ApplicabilityStatus.EXPIRED
    elif juris_app is ApplicabilityStatus.UNCERTAIN or date_app is ApplicabilityStatus.UNCERTAIN:
        overall = ApplicabilityStatus.UNCERTAIN
    elif juris_app is ApplicabilityStatus.APPLICABLE and date_app is ApplicabilityStatus.APPLICABLE:
        overall = ApplicabilityStatus.APPLICABLE
    else:
        overall = ApplicabilityStatus.UNCERTAIN

    requires_review = (
        overall
        in (
            ApplicabilityStatus.UNCERTAIN,
            ApplicabilityStatus.JURISDICTION_MISMATCH,
        )
        or version.requires_human_review
    )

    confidence = 1.0 if overall is ApplicabilityStatus.APPLICABLE else 0.0
    return PolicyApplicability(
        status=overall,
        date_applicability=date_app,
        jurisdiction_applicability=juris_app,
        version_applicability=ver_app,
        reasons=reasons,
        confidence=confidence,
        requires_human_review=requires_review,
    )


@dataclass
class VersionSelection:
    status: ApplicabilityStatus
    selected: PolicyVersion | None = None
    candidates: list[PolicyVersion] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def select_applicable_version(
    versions: Iterable[PolicyVersion], ctx: QueryContext
) -> VersionSelection:
    """Pick the version applicable to the query, or escalate when ambiguous.

    Rules:
    * Prefer the single version whose applicability is ``applicable``.
    * If several versions are applicable, return them all and ask for human review
      (do NOT silently pick the newest upload).
    * If none are applicable, report the strongest non-applicable reason.
    """
    versions = list(versions)
    if not versions:
        return VersionSelection(
            status=ApplicabilityStatus.MISSING_METADATA,
            reasons=["no policy versions provided"],
        )

    evaluated = [(v, evaluate_version_applicability(v, ctx)) for v in versions]
    applicable = [v for v, a in evaluated if a.status is ApplicabilityStatus.APPLICABLE]

    if len(applicable) == 1:
        return VersionSelection(
            status=ApplicabilityStatus.APPLICABLE,
            selected=applicable[0],
            candidates=applicable,
        )
    if len(applicable) > 1:
        return VersionSelection(
            status=ApplicabilityStatus.UNCERTAIN,
            candidates=applicable,
            reasons=[
                "multiple versions are applicable under the query context; human review required"
            ],
        )

    # None applicable: surface the most informative reason among the rest.
    best_non_applicable: ApplicabilityStatus | None = None
    reason_text: str | None = None
    priority = [
        ApplicabilityStatus.REPEALED,
        ApplicabilityStatus.SUPERSEDED,
        ApplicabilityStatus.EXPIRED,
        ApplicabilityStatus.FUTURE_EFFECTIVE,
        ApplicabilityStatus.JURISDICTION_MISMATCH,
        ApplicabilityStatus.UNCERTAIN,
    ]
    for _v, a in evaluated:
        if a.status in priority:
            idx = priority.index(a.status)
            if best_non_applicable is None or idx < priority.index(best_non_applicable):
                best_non_applicable = a.status
                reason_text = a.reasons[0] if a.reasons else a.status.value
    return VersionSelection(
        status=best_non_applicable or ApplicabilityStatus.UNCERTAIN,
        reasons=[reason_text] if reason_text else [],
    )
