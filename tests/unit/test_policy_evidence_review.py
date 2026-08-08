"""Phase 4A unit tests: search_policy_evidence V2 upgrade + evidence review.

Covers:
* page-aware :func:`build_evidence_reference_v2` (page / unavailable locator);
* deterministic applicability annotation (applicable / jurisdiction mismatch /
  expired / missing metadata);
* :func:`review_policy_evidence` rejection categories and the
  ``potential_policy_conflict`` must-abstain rule;
* the upgraded :class:`SearchPolicyEvidenceTool` emitting ``EvidenceReferenceV2``.

All offline, no paid APIs, no fabricated page numbers or metadata.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from app.schemas.domain import EvidenceReference
from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    EvidenceReferenceV2,
    JurisdictionScope,
    LocatorType,
    PolicyStatus,
    PolicyVersion,
)
from app.schemas.retrieval import KnowledgeChunk, RetrievalHit, RetrievalResponse
from app.schemas.semantic_conflict import SemanticRelationType
from app.services.knowledge import KnowledgeRetrievalError
from app.services.policy_applicability import (
    QueryContext,
    query_context_from_jurisdiction_id,
)
from app.services.policy_evidence import (
    build_evidence_reference_v2,
    review_policy_evidence,
)
from app.tools.policy_evidence_tool import (
    SearchPolicyEvidenceArgs,
    SearchPolicyEvidenceTool,
)


def _evidence(document_id: object) -> EvidenceReference:
    return EvidenceReference(
        document_id=document_id,  # type: ignore[arg-type]
        chunk_id="c1",
        title="低空飞行管理暂行规定",
        source_url=None,
        quoted_summary="无人机飞行需提前申报。",
        supports_claim="提供政策依据",
        effective_at=None,
        jurisdiction_id="CN-BJ",
    )


def _hit(
    document_id: object,
    *,
    page_start: int | None,
    page_end: int | None = None,
    final_score: float = 0.9,
) -> RetrievalHit:
    ev = _evidence(document_id)
    chunk = KnowledgeChunk(
        chunk_id="c1",
        document_id=document_id,  # type: ignore[arg-type]
        ordinal=0,
        content="无人机飞行需提前向空管部门申报空域。",
        start_char=0,
        end_char=18,
        page_start=page_start,
        page_end=page_end,
        embedding=[0.0, 0.0, 0.0, 0.0],
        permission_tags=["public"],
    )
    return RetrievalHit(
        evidence=ev,
        chunk=chunk,
        keyword_score=final_score,
        vector_score=final_score,
        hybrid_score=final_score,
        final_score=final_score,
    )


def _version(
    *,
    province_codes: list[str] | None = None,
    effective_from: date | None = date(2020, 1, 1),
    effective_to: date | None = None,
    status: PolicyStatus = PolicyStatus.EFFECTIVE,
) -> PolicyVersion:
    return PolicyVersion(
        version_id="v1",
        policy_id="p1",
        version_label="v1",
        document_number="BJ〔2020〕1号",
        effective_from=effective_from,
        effective_to=effective_to,
        status=status,
        jurisdiction_scope=JurisdictionScope(province_codes=province_codes or ["CN-BJ"]),
    )


def _ctx(jurisdiction_id: str = "CN-BJ", query_date: date = date(2024, 1, 1)) -> QueryContext:
    return query_context_from_jurisdiction_id(jurisdiction_id, query_date)


class _Provider:
    def __init__(self, version: PolicyVersion | None) -> None:
        self._version = version

    def resolve_for_document(self, document_id: object) -> PolicyVersion | None:
        return self._version


# --------------------------------------------------------------------------- #
# build_evidence_reference_v2
# --------------------------------------------------------------------------- #
def test_build_v2_uses_page_locator_when_present() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=3, page_end=4)
    ref = build_evidence_reference_v2(hit, _Provider(_version()), _ctx())
    assert ref.locator.locator_type is LocatorType.PAGE
    assert ref.locator.page_start == 3
    assert ref.locator.page_end == 4
    assert ref.evidence_id.endswith(":c1")


def test_build_v2_unavailable_locator_when_no_page() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=None)
    ref = build_evidence_reference_v2(hit, _Provider(_version()), _ctx())
    assert ref.locator.locator_type is LocatorType.UNAVAILABLE


def test_build_v2_applicable_when_scope_matches_and_in_effect() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=2)
    ref = build_evidence_reference_v2(hit, _Provider(_version()), _ctx("CN-BJ"))
    assert ref.applicability.status is ApplicabilityStatus.APPLICABLE
    assert ref.policy_status is PolicyStatus.EFFECTIVE
    assert ref.document_number == "BJ〔2020〕1号"


def test_build_v2_jurisdiction_mismatch() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=2)
    ref = build_evidence_reference_v2(hit, _Provider(_version()), _ctx("CN-SH"))
    assert ref.applicability.status is ApplicabilityStatus.JURISDICTION_MISMATCH


def test_build_v2_expired_version() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=2)
    version = _version(effective_from=date(2000, 1, 1), effective_to=date(2020, 1, 1))
    ref = build_evidence_reference_v2(hit, _Provider(version), _ctx("CN-BJ"))
    assert ref.applicability.status is ApplicabilityStatus.EXPIRED


def test_build_v2_missing_metadata_without_provider() -> None:
    doc = uuid4()
    hit = _hit(doc, page_start=2)
    ref = build_evidence_reference_v2(hit, None, _ctx())
    assert ref.applicability.status is ApplicabilityStatus.MISSING_METADATA
    assert ref.policy_status is PolicyStatus.UNKNOWN
    assert ref.version_id is None


# --------------------------------------------------------------------------- #
# review_policy_evidence
# --------------------------------------------------------------------------- #
def _v2(
    doc: object,
    *,
    version: PolicyVersion | None = None,
    page: bool = True,
    score: float = 0.9,
    jurisdiction: str = "CN-BJ",
) -> EvidenceReferenceV2:
    hit = _hit(doc, page_start=2 if page else None, final_score=score)
    provider = _Provider(version if version is not None else _version())
    return build_evidence_reference_v2(hit, provider, _ctx(jurisdiction))


def test_review_policy_conflict_with_applicable_evidence_passes() -> None:
    doc = uuid4()
    ref = _v2(doc)
    result = review_policy_evidence(
        [ref], relation_type=SemanticRelationType.POTENTIAL_POLICY_CONFLICT
    )
    assert result.force_abstention is False
    assert result.applicable_count == 1
    assert result.rejected_count == 0


def test_review_policy_conflict_without_applicable_evidence_abstains() -> None:
    doc = uuid4()
    ref = _v2(doc, version=_version(effective_from=date(2000, 1, 1), effective_to=date(2020, 1, 1)))
    result = review_policy_evidence(
        [ref], relation_type=SemanticRelationType.POTENTIAL_POLICY_CONFLICT
    )
    assert result.force_abstention is True
    assert result.rejected_count == 1
    assert "expired" in result.rejection_reasons


def test_review_rejects_no_page_locator() -> None:
    doc = uuid4()
    ref = _v2(doc, page=False)
    result = review_policy_evidence([ref])
    assert result.rejected_count == 1
    assert "no_page_locator" in result.rejection_reasons


def test_review_rejects_low_score_as_unsupported() -> None:
    doc = uuid4()
    ref = _v2(doc, score=0.1)
    result = review_policy_evidence([ref])
    assert result.rejected_count == 1
    assert "unsupported_low_score" in result.rejection_reasons


def test_review_non_policy_relation_does_not_force_abstention() -> None:
    doc = uuid4()
    ref = _v2(doc, version=_version(effective_from=date(2000, 1, 1), effective_to=date(2020, 1, 1)))
    # A non-policy-conflict relation is not forced to abstain; rejected evidence
    # is only flagged for human review.
    result = review_policy_evidence([ref], relation_type=SemanticRelationType.OBJECTIVE_CONFLICT)
    assert result.force_abstention is False
    assert result.rejected_count == 1


# --------------------------------------------------------------------------- #
# Upgraded tool
# --------------------------------------------------------------------------- #
class _FakeRetrieval:
    def __init__(self, response: RetrievalResponse, *, fail: bool = False) -> None:
        self._response = response
        self._fail = fail

    async def search(self, query: object) -> RetrievalResponse:
        if self._fail:
            raise KnowledgeRetrievalError(code="KNOWLEDGE_UNAVAILABLE", message="x")
        return self._response


async def test_tool_emits_v2_with_provider() -> None:
    doc = uuid4()
    resp = RetrievalResponse(filtered_candidate_count=1, results=[_hit(doc, page_start=5)])
    tool = SearchPolicyEvidenceTool(_FakeRetrieval(resp), version_provider=_Provider(_version()))
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="CN-BJ", scenario_type="河道巡检")
    )
    assert record.status.value == "success"
    assert len(output.policy_evidence) == 1
    ref = output.policy_evidence[0]
    assert ref.locator.locator_type is LocatorType.PAGE
    assert ref.applicability.status is ApplicabilityStatus.APPLICABLE
    assert output.has_applicable_evidence is True
    assert output.applicability_summary.get("applicable") == 1


async def test_tool_legacy_path_has_empty_v2_without_provider() -> None:
    doc = uuid4()
    resp = RetrievalResponse(filtered_candidate_count=1, results=[_hit(doc, page_start=5)])
    tool = SearchPolicyEvidenceTool(_FakeRetrieval(resp))
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="CN-BJ", scenario_type="河道巡检")
    )
    assert output.policy_evidence == []
    assert output.status == "found"


# --------------------------------------------------------------------------- #
# query_context_from_jurisdiction_id: knowledge-corpus slug -> GB codes
# --------------------------------------------------------------------------- #
def test_query_context_maps_jinan_slug_to_gb_codes() -> None:
    ctx = _ctx("jinan", date(2026, 8, 8))
    assert ctx.country_codes == {"CN"}
    assert ctx.province_codes == {"CN-37"}
    assert ctx.city_codes == {"CN-37-3701"}


def test_query_context_maps_national_slug_to_country_only() -> None:
    ctx = _ctx("national", date(2026, 8, 8))
    assert ctx.country_codes == {"CN"}
    assert ctx.province_codes == set()
    assert ctx.city_codes == set()


def test_query_context_maps_shandong_slug_to_province() -> None:
    ctx = _ctx("shandong", date(2026, 8, 8))
    assert ctx.country_codes == {"CN"}
    assert ctx.province_codes == {"CN-37"}
    assert ctx.city_codes == set()


def test_query_context_unknown_slug_falls_back_to_hyphen_split() -> None:
    ctx = _ctx("CN-BJ", date(2026, 8, 8))
    assert ctx.country_codes == {"CN"}
    assert ctx.province_codes == {"CN-BJ"}
    assert ctx.city_codes == set()


def test_jinan_scope_applies_to_jinan_slug_query() -> None:
    """A jinan-scoped policy version is APPLICABLE to a 'jinan' requirement."""
    version = _version(province_codes=["CN-37"])
    doc = uuid4()
    hit = _hit(doc, page_start=3, page_end=4)
    ref = build_evidence_reference_v2(hit, _Provider(version), _ctx("jinan", date(2026, 8, 8)))
    assert ref.applicability.status is ApplicabilityStatus.APPLICABLE
    assert ref.applicability.requires_human_review is False
