"""Policy-evidence enrichment and review (Phase 4A).

This module connects three previously separate concerns:

* the retrieval hit (``RetrievalHit`` carrying a ``KnowledgeChunk`` with page
  spans) to a stable, page/version-aware :class:`EvidenceReferenceV2`;
* the policy version metadata (resolved by an injected
  :class:`PolicyVersionProvider`) to a deterministic applicability verdict;
* the deterministic :func:`review_policy_evidence` that rejects
  wrong-region / wrong-time / expired / superseded / no-page / unsupported
  evidence and forces a ``potential_policy_conflict`` decision to abstain when
  no applicable + supported evidence exists.

No model is involved. Every rule is explicit and testable. The review never
guesses a legal effect; it only classifies evidence against the metadata that
was actually extracted (or explicitly marks it ``missing_metadata``).
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    EvidenceLocator,
    EvidenceReferenceV2,
    EvidenceReviewFinding,
    EvidenceSupportStatus,
    LocatorType,
    PolicyApplicability,
    PolicyStatus,
    PolicyVersion,
)
from app.schemas.policy_evidence import (
    EvidenceReviewResult as PolicyEvidenceReviewResult,
)
from app.schemas.retrieval import RetrievalHit
from app.services.policy_applicability import QueryContext, evaluate_version_applicability

#: Retrieval relevance below this score cannot support a policy-conflict claim,
#: even when the version is applicable. Conservative on purpose.
MIN_SUPPORT_SCORE = 0.30


class PolicyVersionProvider(Protocol):
    """Resolves the policy version (with jurisdiction scope + dates) for a doc.

    Production binds this to the policy DB; the evaluation runner binds it to the
    dev/holdout policy metadata. It must never fabricate a version.
    """

    def resolve_for_document(self, document_id: UUID) -> PolicyVersion | None:
        """Return the policy version relevant to ``document_id``, or ``None``."""
        ...


_REJECT_REASON_MESSAGES: dict[str, str] = {
    "no_page_locator": "证据缺少可定位页码（locator=unavailable），不可作为可信引用",
    "wrong_region": "证据适用地区与查询地区不匹配（jurisdiction_mismatch）",
    "wrong_time": "证据生效日期晚于查询日期，尚未生效（future_effective）",
    "expired": "证据对应版本已过期（expired）",
    "superseded": "证据对应版本已被替代（superseded）",
    "repealed": "证据对应版本已被撤销（repealed）",
    "not_applicable": "证据不适用于查询上下文（not_applicable）",
    "missing_metadata": "证据缺少可用的版本/有效期元数据，无法判定适用性",
    "uncertain_applicability": "证据适用性不确定，需人工复核",
    "unsupported_low_score": "证据相关性分数过低，不足以支持政策冲突断言",
}


def build_evidence_reference_v2(
    hit: RetrievalHit,
    version_provider: PolicyVersionProvider | None,
    ctx: QueryContext,
    *,
    min_support_score: float = MIN_SUPPORT_SCORE,
) -> EvidenceReferenceV2:
    """Build a page/version-aware V2 evidence reference from a retrieval hit.

    The locator is ``page`` when the chunk carries a 1-based ``page_start``;
    otherwise it is ``unavailable`` (never a fabricated page number). The
    applicability verdict is computed from the resolved policy version and the
    query context. When no version is resolved, applicability is
    ``missing_metadata`` -- we do not guess.
    """
    from app.schemas.policy_evidence import evidence_id_for

    chunk = hit.chunk
    if chunk.page_start is not None:
        locator = EvidenceLocator(
            locator_type=LocatorType.PAGE,
            page_start=chunk.page_start,
            page_end=chunk.page_end or chunk.page_start,
        )
    else:
        locator = EvidenceLocator(locator_type=LocatorType.UNAVAILABLE)

    document_id = hit.evidence.document_id
    version = version_provider.resolve_for_document(document_id) if version_provider else None

    if version is not None:
        applicability = evaluate_version_applicability(version, ctx)
        policy_status = version.status
        jurisdiction_scope = version.jurisdiction_scope
        publication_date = version.publication_date
        effective_from = version.effective_from
        effective_to = version.effective_to
        document_number = version.document_number
        issuing_authorities = version.issuing_authorities
        version_id = version.version_id
        policy_id = version.policy_id
        source_document_hash = version.source_document_hash
    else:
        applicability = PolicyApplicability(
            status=ApplicabilityStatus.MISSING_METADATA,
            reasons=["no policy version metadata resolved for document"],
            requires_human_review=True,
        )
        policy_status = PolicyStatus.UNKNOWN
        jurisdiction_scope = None
        publication_date = None
        effective_from = None
        effective_to = None
        document_number = None
        issuing_authorities = []
        version_id = None
        policy_id = None
        source_document_hash = None

    return EvidenceReferenceV2(
        evidence_id=evidence_id_for(document_id, chunk.chunk_id),
        document_id=document_id,
        policy_id=policy_id,
        version_id=version_id,
        title=hit.evidence.title,
        document_number=document_number,
        issuing_authorities=list(issuing_authorities),
        locator=locator,
        excerpt=chunk.content,
        jurisdiction_scope=jurisdiction_scope,
        publication_date=publication_date,
        effective_from=effective_from,
        effective_to=effective_to,
        policy_status=policy_status,
        applicability=applicability,
        retrieval_score=hit.final_score,
        rerank_score=hit.rerank_score,
        source_url=hit.evidence.source_url,
        source_document_hash=source_document_hash,
        # The tool does not assert support; the deterministic review decides.
        evidence_support_status=EvidenceSupportStatus.UNVERIFIABLE,
        requires_human_review=applicability.requires_human_review,
    )


def review_policy_evidence(
    evidence: list[EvidenceReferenceV2],
    *,
    relation_type: object | None = None,
    min_support_score: float = MIN_SUPPORT_SCORE,
) -> PolicyEvidenceReviewResult:
    """Deterministically review policy evidence and decide abstention.

    Rejection categories (each emitted as a finding):

    * ``no_page_locator`` -- locator is ``unavailable``;
    * ``wrong_region`` -- applicability ``jurisdiction_mismatch``;
    * ``wrong_time`` -- applicability ``future_effective``;
    * ``expired`` / ``superseded`` / ``repealed`` -- version lifecycle status;
    * ``not_applicable`` / ``missing_metadata`` -- scope/date unknown;
    * ``unsupported_low_score`` -- applicable but relevance below threshold.

    A ``potential_policy_conflict`` relation with no applicable + supported
    evidence forces abstention (``force_abstention=True``).
    """
    findings: list[EvidenceReviewFinding] = []
    applicable_count = 0
    uncertain_count = 0
    rejected_count = 0
    has_applicable_supported = False
    rejection_reasons: list[str] = []

    from app.schemas.semantic_conflict import SemanticRelationType

    for ev in evidence:
        status = ev.applicability.status
        reasons: list[str] = []

        if ev.locator.locator_type is LocatorType.UNAVAILABLE:
            reasons.append("no_page_locator")
        if status is ApplicabilityStatus.JURISDICTION_MISMATCH:
            reasons.append("wrong_region")
        elif status is ApplicabilityStatus.FUTURE_EFFECTIVE:
            reasons.append("wrong_time")
        elif status is ApplicabilityStatus.EXPIRED:
            reasons.append("expired")
        elif status is ApplicabilityStatus.SUPERSEDED:
            reasons.append("superseded")
        elif status is ApplicabilityStatus.REPEALED:
            reasons.append("repealed")
        elif status is ApplicabilityStatus.NOT_APPLICABLE:
            reasons.append("not_applicable")
        elif status is ApplicabilityStatus.MISSING_METADATA:
            reasons.append("missing_metadata")
        elif status is ApplicabilityStatus.UNCERTAIN:
            reasons.append("uncertain_applicability")

        # Support determination only matters when the version is applicable and
        # carries no other rejection reason (a missing page is itself a reject).
        support = ev.evidence_support_status
        if status is ApplicabilityStatus.APPLICABLE and not reasons:
            score = ev.retrieval_score
            if score is not None and score < min_support_score:
                support = EvidenceSupportStatus.UNSUPPORTED
                reasons.append("unsupported_low_score")
            else:
                support = EvidenceSupportStatus.SUPPORTED

        if reasons:
            rejected_count += 1
            for reason in reasons:
                rejection_reasons.append(reason)
                findings.append(
                    EvidenceReviewFinding(
                        code=reason,
                        severity="error",
                        message=_REJECT_REASON_MESSAGES[reason],
                        evidence_id=ev.evidence_id,
                    )
                )
        elif status is ApplicabilityStatus.APPLICABLE and support in (
            EvidenceSupportStatus.SUPPORTED,
            EvidenceSupportStatus.PARTIALLY_SUPPORTED,
        ):
            applicable_count += 1
            has_applicable_supported = True
        else:
            uncertain_count += 1
            findings.append(
                EvidenceReviewFinding(
                    code="uncertain_applicability",
                    severity="warning",
                    message=_REJECT_REASON_MESSAGES["uncertain_applicability"],
                    evidence_id=ev.evidence_id,
                )
            )

    force_abstention = bool(
        relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT
        and not has_applicable_supported
    )

    requires_human_review = rejected_count > 0 or uncertain_count > 0 or force_abstention

    return PolicyEvidenceReviewResult(
        approved=(rejected_count == 0),
        support_status=(
            EvidenceSupportStatus.SUPPORTED
            if has_applicable_supported
            else EvidenceSupportStatus.UNVERIFIABLE
        ),
        findings=findings,
        applicable_count=applicable_count,
        uncertain_count=uncertain_count,
        rejected_count=rejected_count,
        rejection_reasons=sorted(set(rejection_reasons)),
        requires_human_review=requires_human_review,
        force_abstention=force_abstention,
    )
