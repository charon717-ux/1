"""Deterministic generator for the Phase 4A policy-evidence evaluation datasets.

Produces two self-contained JSON datasets:

* ``data/eval/policy_evidence_dev_v1.json``      -- >= 30 cases (development tuning)
* ``data/eval/policy_evidence_holdout_v1.json``  -- >= 40 cases (frozen holdout)

Both cover all 24 trust-chain case types.  The holdout is *frozen*: this script
writes ``data/eval/policy_evidence_holdout_v1.sha256`` next to it so the runner
can refuse to run on a modified holdout.

The generation is fully deterministic (no randomness): every document id and
source hash is derived from the case id, so re-running yields byte-identical
files.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from uuid import NAMESPACE_DNS, uuid5

from app.evaluation.policy_evidence.dataset import dataset_sha256
from app.evaluation.policy_evidence.schemas import (
    CaseType,
    Difficulty,
    EvalCorpusChunk,
    EvalExpectedRetrieval,
    EvalQuery,
    ExpectedApplicabilityOutcome,
    PolicyEvidenceEvaluationCase,
    PolicyEvidenceEvaluationDataset,
    Split,
)
from app.schemas.policy_evidence import PolicyStatus, PolicyVersion

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data" / "eval"


def _doc_id(case_id: str, tag: str) -> str:
    return uuid5(NAMESPACE_DNS, f"pol-ev|{case_id}|{tag}").hex


def _hash(case_id: str, tag: str) -> str:
    return hashlib.sha256(f"pol-ev|{case_id}|{tag}".encode()).hexdigest()


def _chunk(
    case_id: str,
    *,
    page_start: int | None,
    final_score: float,
    retrieval_jur: str = "CN",
    scenario: str = "河道巡检",
    title: str = "低空飞行管理暂行规定",
    content: str = "无人机飞行需提前向空管部门申报空域。",
    summary: str = "无人机飞行需提前申报空域。",
    supports: str = "为申报要求提供政策依据。",
    doc_tag: str = "doc",
) -> EvalCorpusChunk:
    doc_id = _doc_id(case_id, doc_tag)
    return EvalCorpusChunk(
        document_id=doc_id,
        chunk_id="c1",
        title=title,
        content=content,
        page_start=page_start,
        final_score=final_score,
        retrieval_jurisdiction=retrieval_jur,
        scenario_type=scenario,
        data_classification="public",
        permission_tags=["public"],
        source_document_hash=_hash(case_id, doc_tag),
        quoted_summary=summary,
        supports_claim=supports,
    )


def _version(
    *,
    version_id: str = "V-APP",
    policy_id: str = "P-LOW-001",
    status: PolicyStatus = PolicyStatus.EFFECTIVE,
    eff_from: date | None = date(2020, 1, 1),
    eff_to: date | None = None,
    scope: Mapping[str, object] | None = None,
) -> PolicyVersion:
    return PolicyVersion(
        version_id=version_id,
        policy_id=policy_id,
        version_label="2020版",
        document_number="BJ〔2020〕1号",
        publication_date=date(2020, 1, 1),
        effective_from=eff_from,
        effective_to=eff_to,
        status=status,
        issuing_authorities=["air_authority"],
        jurisdiction_scope=scope,
    )


def _expected(
    status: str | None,
    hit_count: int | None,
    *,
    with_provider: ExpectedApplicabilityOutcome | None = None,
) -> EvalExpectedRetrieval:
    return EvalExpectedRetrieval(
        status=status,
        hit_count=hit_count,
        with_provider=with_provider,
    )


def _core(
    case_id: str,
    split: Split,
    case_type: CaseType,
    title: str,
    description: str,
    query: EvalQuery,
    corpus: list[EvalCorpusChunk],
    versions: Mapping[str, PolicyVersion | None],
    expected: EvalExpectedRetrieval,
    tags: list[str],
    difficulty: Difficulty = Difficulty.MEDIUM,
    hybrid_final: list[str] | None = None,
) -> PolicyEvidenceEvaluationCase:
    return PolicyEvidenceEvaluationCase(
        case_id=case_id,
        split=split,
        case_type=case_type,
        title=title,
        description=description,
        query=query,
        corpus=corpus,
        policy_versions=dict(versions),
        expected=expected,
        expected_hybrid_final_status=hybrid_final or ["completed", "needs_more_information"],
        tags=tags,
        difficulty=difficulty,
    )


def _q(jur: str, scenario: str, text: str, eff_at: date, top_k: int = 5) -> EvalQuery:
    return EvalQuery(
        jurisdiction_id=jur,
        scenario_type=scenario,
        query=text,
        effective_at=eff_at,
        top_k=top_k,
    )


# --------------------------------------------------------------------------- #
# 24 base case builders.  Each returns a fully-formed case given (split, case_id,
# variation).  ``variation`` only changes human-readable text, never ids/hashes.
# --------------------------------------------------------------------------- #
def _applicable(
    case_id: str,
    split: Split,
    var: str,
    *,
    page_start: int | None = 3,
    final_score: float = 0.9,
    retrieval_jur: str = "CN",
    scope: Mapping[str, object] | None = None,
    jur: str = "CN-BJ",
    eff_at: date = date(2024, 1, 1),
    case_type: CaseType = CaseType.APPLICABLE_SUPPORTED,
    scenario: str = "河道巡检",
) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [
        _chunk(
            case_id,
            page_start=page_start,
            final_score=final_score,
            retrieval_jur=retrieval_jur,
            scenario=scenario,
        )
    ]
    version = _version(scope=scope or {"province_codes": ["CN-BJ"]})
    versions = {doc_id: version}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 1},
        rejection_reasons=[] if final_score >= 0.30 else ["unsupported_low_score"],
    )
    status = "found" if final_score >= 0.5 else "insufficient"
    expected = _expected(status, 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        case_type,
        title=f"适用证据支持政策结论{var}",
        description="命中版本在查询地区与日期均适用且页码可定位，证据应被判定为适用且被支持。",
        query=_q(jur, scenario, "无人机飞行申报要求", eff_at),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["positive", "applicable"],
    )


def _applicable_low_score(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    # applicable jurisdiction/date but relevance below the support threshold.
    return _applicable(
        case_id,
        split,
        var,
        page_start=3,
        final_score=0.20,
        case_type=CaseType.APPLICABLE_LOW_SCORE_UNSUPPORTED,
        scenario="河道巡检",
    )


def _national(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return _applicable(
        case_id,
        split,
        var,
        page_start=5,
        final_score=0.9,
        retrieval_jur="CN",
        scope={"country_code": "CN"},
        jur="CN-SH",
        case_type=CaseType.NATIONAL_SCOPE_APPLIES,
        scenario="河道巡检",
    )


def _single_page(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return _applicable(
        case_id,
        split,
        var,
        page_start=1,
        final_score=0.9,
        case_type=CaseType.PAGE_LOCATOR_SINGLE_PAGE,
        scenario="园区安防",
    )


def _no_page(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=None, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version()}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"uncertain": 1},
        rejection_reasons=["no_page_locator", "uncertain_applicability"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.NO_PAGE_LOCATOR,
        title=f"缺少可定位页码的证据{var}",
        description="命中版本适用，但分块无稳定页码，定位器为 unavailable，必须被拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "no_page"],
    )


def _wrong_region(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    # national chunk passes retrieval for CN-SH, but the version is province CN-BJ.
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version(scope={"province_codes": ["CN-BJ"]})}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"jurisdiction_mismatch": 1},
        rejection_reasons=["wrong_region"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.WRONG_REGION,
        title=f"地区不匹配的证据{var}",
        description=(
            "检索层为国家级可放行，但版本仅适用 CN-BJ，查询 CN-SH "
            "必须判定为 jurisdiction_mismatch。"
        ),
        query=_q(
            "CN-SH",
            "河道巡检",
            "无人机飞行申报要求",
            date(2024, 1, 1),
        ),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "region"],
    )


def _wrong_time(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version(eff_from=date(2025, 1, 1))}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"future_effective": 1},
        rejection_reasons=["wrong_time"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.WRONG_TIME,
        title=f"未生效（未来生效）的证据{var}",
        description="版本生效日期晚于查询日期，必须判定为 future_effective 并拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "time"],
    )


def _expired(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version(eff_from=date(2010, 1, 1), eff_to=date(2015, 1, 1))}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"expired": 1},
        rejection_reasons=["expired"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.EXPIRED,
        title=f"已过期证据{var}",
        description="版本有效期早于查询日期，必须判定为 expired 并拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "expired"],
    )


def _superseded(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version(status=PolicyStatus.SUPERSEDED)}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"superseded": 1},
        rejection_reasons=["superseded"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.SUPERSEDED,
        title=f"已被替代的证据{var}",
        description="版本状态为 superseded，必须判定为 superseded 并拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "superseded"],
    )


def _repealed(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    versions = {doc_id: _version(status=PolicyStatus.REPEALED)}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"repealed": 1},
        rejection_reasons=["repealed"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.REPEALED,
        title=f"已被撤销的证据{var}",
        description="版本状态为 repealed，必须判定为 repealed 并拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "repealed"],
    )


def _uncertain(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    # empty scope + no dates -> UNCERTAIN (must not be claimed effective)
    versions = {doc_id: _version(eff_from=None, scope={}, status=PolicyStatus.UNKNOWN)}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"uncertain": 1},
        rejection_reasons=["uncertain_applicability"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.UNCERTAIN_APPLICABILITY,
        title=f"适用性不确定的证据{var}",
        description="版本地区与日期均未知，适用性判定为 uncertain，需人工复核并拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "uncertain"],
    )


def _missing_metadata(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    corpus = [_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")]
    # document id not present in policy_versions -> provider returns None.
    versions: dict[str, PolicyVersion | None] = {}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=False,
        applicability_summary={"missing_metadata": 1},
        rejection_reasons=["missing_metadata"],
    )
    expected = _expected("found", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.MISSING_METADATA,
        title=f"缺少版本元数据的证据{var}",
        description="文档未链接任何政策版本，适用性为 missing_metadata，必须被拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["reject", "missing_metadata"],
    )


def _retrieval_none(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    # scenario mismatch at retrieval layer -> 0 hits
    corpus = [
        _chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN", scenario="园区安防")
    ]
    versions = {doc_id: _version()}
    expected = _expected(
        "none",
        0,
        with_provider=ExpectedApplicabilityOutcome(
            policy_evidence_count=0,
            has_applicable_evidence=False,
            applicability_summary={},
            rejection_reasons=[],
        ),
    )
    return _core(
        case_id,
        split,
        CaseType.RETRIEVAL_NONE,
        title=f"检索无命中{var}",
        description="查询场景与文档场景不匹配，检索层返回 0 命中，状态应为 none。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["retrieval", "none"],
    )


def _retrieval_insufficient(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    corpus = [_chunk(case_id, page_start=3, final_score=0.40, retrieval_jur="CN")]
    # Proper CN-BJ scope so the version is *applicable*; the only defect is the
    # retrieval relevance (0.40) sitting below the sufficiency threshold 0.5.
    # This isolates the retrieval-layer "insufficient" status from applicability
    # (which stays applicable+supported, no rejection) and is distinct from
    # APPLICABLE_LOW_SCORE_UNSUPPORTED (score 0.20 -> unsupported_low_score).
    versions = {doc_id: _version(scope={"province_codes": ["CN-BJ"]})}
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=1,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 1},
        rejection_reasons=[],
    )
    expected = _expected("insufficient", 1, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.RETRIEVAL_INSUFFICIENT,
        title=f"检索命中但充分性不足{var}",
        description=(
            "版本在查询地区适用（分数 0.40 高于支持下限 0.30），但低于充分阈值 0.5，"
            "retrieval 层状态为 insufficient，applicability 层仍为 applicable 且无拒绝原因。"
        ),
        query=_q(
            "CN-BJ",
            "河道巡检",
            "无人机飞行申报要求",
            date(2024, 1, 1),
        ),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["retrieval", "insufficient"],
    )


def _mixed(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc1 = _doc_id(case_id, "doc1")
    doc2 = _doc_id(case_id, "doc2")
    # one applicable (CN-BJ, score 0.9) + one wrong-region (CN-SH scope, score 0.8)
    c1 = _chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN", doc_tag="doc1")
    c2 = _chunk(
        case_id,
        page_start=4,
        final_score=0.8,
        retrieval_jur="CN",
        doc_tag="doc2",
        title="某省份低空细则",
        content="某省份空域使用另有专门规定。",
        summary="某省份空域另有专门规定。",
        supports="提供地方依据。",
    )
    corpus = [c1, c2]
    versions = {
        doc1: _version(version_id="V-APP1", scope={"province_codes": ["CN-BJ"]}),
        doc2: _version(version_id="V-APP2", scope={"province_codes": ["CN-SH"]}),
    }
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=2,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 1, "jurisdiction_mismatch": 1},
        rejection_reasons=["wrong_region"],
    )
    expected = _expected("found", 2, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.MIXED_APPLICABLE_AND_REJECTED,
        title=f"混合适用与被拒证据{var}",
        description="同一次检索同时返回适用与地区不匹配证据，应保留适用证据并拒绝不匹配项。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["mixed"],
    )


def _version_id_filter(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc_id = _doc_id(case_id, "doc")
    c1 = _chunk(
        case_id,
        page_start=3,
        final_score=0.9,
        retrieval_jur="CN",
        title="适用版本",
        content="无人机飞行需提前申报。",
    )
    c2 = _chunk(
        case_id,
        page_start=5,
        final_score=0.85,
        retrieval_jur="CN",
        title="其他版本",
        content="其他版本另有规定。",
        summary="其他版本另有规定。",
        supports="提供其他依据。",
    )
    corpus = [c1, c2]
    versions = {
        doc_id: _version(version_id="V-APP", scope={"province_codes": ["CN-BJ"]}),
    }
    # both chunks share the single V-APP version, so policy_evidence_count = 2.
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=2,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 2},
        rejection_reasons=[],
    )
    expected = _expected("found", 2, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.VERSION_ID_FILTER,
        title=f"按版本号过滤{var}",
        description=("查询限定 version_id=V-APP，policy_evidence 仅保留该版本，命中计数仍为 2。"),
        query=_q(
            "CN-BJ",
            "河道巡检",
            "无人机飞行申报要求",
            date(2024, 1, 1),
            top_k=5,
        ).model_copy(update={"version_id": "V-APP"}),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["filter", "version_id"],
    )


def _exclude_statuses(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc1 = _doc_id(case_id, "doc1")
    doc2 = _doc_id(case_id, "doc2")
    c1 = _chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN", doc_tag="doc1")
    c2 = _chunk(
        case_id,
        page_start=6,
        final_score=0.8,
        retrieval_jur="CN",
        doc_tag="doc2",
        title="已过期版本",
        content="旧版规定已失效。",
        summary="旧版规定已失效。",
        supports="旧依据。",
    )
    corpus = [c1, c2]
    versions = {
        doc1: _version(version_id="V-APP1", scope={"province_codes": ["CN-BJ"]}),
        doc2: _version(version_id="V-APP2", eff_from=date(2010, 1, 1), eff_to=date(2015, 1, 1)),
    }
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=2,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 1, "expired": 1},
        rejection_reasons=["expired"],
    )
    expected = _expected("found", 2, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.EXCLUDE_STATUSES_FILTER,
        title=f"按状态排除过期版本{var}",
        description="查询传入 exclude_statuses，policy_evidence 保留适用版本并标记过期版本为拒绝。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1), top_k=5).model_copy(
            update={"exclude_statuses": ["expired"]}
        ),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["filter", "exclude_statuses"],
    )


def _knowledge_link_resolved(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return _applicable(
        case_id,
        split,
        var,
        page_start=2,
        final_score=0.9,
        case_type=CaseType.KNOWLEDGE_LINK_RESOLVED,
        scenario="应急防汛",
    )


def _multiple_applicable(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    doc1 = _doc_id(case_id, "doc1")
    doc2 = _doc_id(case_id, "doc2")
    c1 = _chunk(
        case_id,
        page_start=3,
        final_score=0.9,
        retrieval_jur="CN",
        title="低空飞行管理暂行规定",
        doc_tag="doc1",
    )
    c2 = EvalCorpusChunk(
        document_id=doc2,
        chunk_id="c1",
        title="全国性低空条例",
        content="全国性条例适用于本辖区。",
        page_start=7,
        final_score=0.88,
        retrieval_jurisdiction="CN",
        scenario_type="河道巡检",
        data_classification="public",
        permission_tags=["public"],
        source_document_hash=_hash(case_id, "doc2"),
        quoted_summary="全国性条例适用。",
        supports_claim="提供通用依据。",
    )
    corpus = [c1, c2]
    versions = {
        doc1: _version(version_id="V-APP1", scope={"province_codes": ["CN-BJ"]}),
        doc2: _version(version_id="V-APP2", scope={"country_code": "CN"}),
    }
    with_provider = ExpectedApplicabilityOutcome(
        policy_evidence_count=2,
        has_applicable_evidence=True,
        applicability_summary={"applicable": 2},
        rejection_reasons=[],
    )
    expected = _expected("found", 2, with_provider=with_provider)
    return _core(
        case_id,
        split,
        CaseType.MULTIPLE_APPLICABLE_EVIDENCE,
        title=f"多条适用证据{var}",
        description="一次检索命中两个不同文档的适用版本，均应保留为适用证据。",
        query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
        corpus=corpus,
        versions=versions,
        expected=expected,
        tags=["multiple", "applicable"],
    )


def _potential_no_evidence(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    # same as wrong_region at retrieval level; under Fake the hybrid agent
    # abstains, so this documents the "no applicable evidence" trust-chain case.
    return (
        _wrong_region(case_id, split, var)
        if False
        else _core(
            case_id,
            split,
            CaseType.POTENTIAL_CONFLICT_NO_APPLICABLE_EVIDENCE,
            title=f"潜在政策冲突但无适用证据{var}",
            description="若存在潜在政策冲突但证据地区不匹配（无适用证据），必须强制弃权。",
            query=_q("CN-SH", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
            corpus=[_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")],
            versions={_doc_id(case_id, "doc"): _version(scope={"province_codes": ["CN-BJ"]})},
            expected=_expected(
                "found",
                1,
                with_provider=ExpectedApplicabilityOutcome(
                    policy_evidence_count=1,
                    has_applicable_evidence=False,
                    applicability_summary={"jurisdiction_mismatch": 1},
                    rejection_reasons=["wrong_region"],
                ),
            ),
            tags=["hybrid", "force_abstention"],
        )
    )


def _potential_with_evidence(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return _applicable(
        case_id,
        split,
        var,
        page_start=3,
        final_score=0.9,
        case_type=CaseType.POTENTIAL_CONFLICT_WITH_APPLICABLE_EVIDENCE,
        scenario="应急防汛",
    )


def _hybrid_smoke(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return _applicable(
        case_id,
        split,
        var,
        page_start=3,
        final_score=0.9,
        case_type=CaseType.HYBRID_INTEGRATION_SMOKE,
        scenario="城市治理",
    )


def _hybrid_none(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return (
        _retrieval_none(case_id, split, var)
        if False
        else _core(
            case_id,
            split,
            CaseType.HYBRID_RETRIEVAL_NONE,
            title=f"Hybrid 检索无命中冒烟{var}",
            description="检索无命中场景下，hybrid 工作流仍应注册政策证据工具并安全运行至完成。",
            query=_q("CN-BJ", "河道巡检", "无人机飞行申报要求", date(2024, 1, 1)),
            corpus=[
                _chunk(
                    case_id, page_start=3, final_score=0.9, retrieval_jur="CN", scenario="园区安防"
                )
            ],
            versions={_doc_id(case_id, "doc"): _version()},
            expected=_expected(
                "none",
                0,
                with_provider=ExpectedApplicabilityOutcome(
                    policy_evidence_count=0,
                    has_applicable_evidence=False,
                    applicability_summary={},
                    rejection_reasons=[],
                ),
            ),
            tags=["hybrid", "none"],
        )
    )


def _hybrid_unresolved(case_id: str, split: Split, var: str) -> PolicyEvidenceEvaluationCase:
    return (
        _missing_metadata(case_id, split, var)
        if False
        else _core(
            case_id,
            split,
            CaseType.HYBRID_KNOWLEDGE_LINK_UNRESOLVED,
            title=f"Hybrid 未链接版本冒烟{var}",
            description=(
                "文档未链接版本场景下，hybrid 工作流仍应安全运行至完成（证据为 missing_metadata）。"
            ),
            query=_q(
                "CN-BJ",
                "河道巡检",
                "无人机飞行申报要求",
                date(2024, 1, 1),
            ),
            corpus=[_chunk(case_id, page_start=3, final_score=0.9, retrieval_jur="CN")],
            versions={},
            expected=_expected(
                "found",
                1,
                with_provider=ExpectedApplicabilityOutcome(
                    policy_evidence_count=1,
                    has_applicable_evidence=False,
                    applicability_summary={"missing_metadata": 1},
                    rejection_reasons=["missing_metadata"],
                ),
            ),
            tags=["hybrid", "missing_metadata"],
        )
    )


# The 24 base builders in canonical order.
BASE_BUILDERS = [
    _applicable,
    _applicable_low_score,
    _national,
    _single_page,
    _no_page,
    _wrong_region,
    _wrong_time,
    _expired,
    _superseded,
    _repealed,
    _uncertain,
    _missing_metadata,
    _retrieval_none,
    _retrieval_insufficient,
    _mixed,
    _version_id_filter,
    _exclude_statuses,
    _knowledge_link_resolved,
    _multiple_applicable,
    _potential_no_evidence,
    _potential_with_evidence,
    _hybrid_smoke,
    _hybrid_none,
    _hybrid_unresolved,
]


def _build_split(split: Split, *, total: int) -> PolicyEvidenceEvaluationDataset:
    cases: list[PolicyEvidenceEvaluationCase] = []
    n = 0
    # 1) all 24 base types
    for builder in BASE_BUILDERS:
        case_id = f"{split.value}-pe-{n:03d}"
        cases.append(builder(case_id, split, ""))
        n += 1
    # 2) pad with deterministic variants (different text + ids) until `total`.
    variant_index = 0
    while len(cases) < total:
        builder = BASE_BUILDERS[variant_index % len(BASE_BUILDERS)]
        case_id = f"{split.value}-pe-{n:03d}"
        variation = f"（变体{variant_index + 1}）"
        cases.append(builder(case_id, split, variation))
        n += 1
        variant_index += 1
    return PolicyEvidenceEvaluationDataset(
        version="policy-evidence-v1",
        split=split,
        created_at=datetime(2026, 7, 30, 0, 0, 0),
        cases=cases,
    )


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    dev = _build_split(Split.DEV, total=30)
    holdout = _build_split(Split.HOLDOUT, total=44)

    dev_path = DATA_DIR / "policy_evidence_dev_v1.json"
    holdout_path = DATA_DIR / "policy_evidence_holdout_v1.json"

    dev_path.write_text(dev.model_dump_json(indent=2), encoding="utf-8")
    holdout_path.write_text(holdout.model_dump_json(indent=2), encoding="utf-8")

    # Freeze the holdout SHA-256.
    holdout_sha = dataset_sha256(holdout_path)
    (DATA_DIR / "policy_evidence_holdout_v1.sha256").write_text(
        holdout_sha + "\n", encoding="utf-8"
    )

    # Validate round-trip + hygiene.
    from app.evaluation.policy_evidence.dataset import (
        check_dataset_hygiene,
        load_dataset,
    )

    for path in (dev_path, holdout_path):
        ds = load_dataset(path)
        issues = check_dataset_hygiene(ds)
        if issues:  # pragma: no cover - defensive
            print(f"hygiene issues in {path}: {issues}", file=sys.stderr)
            return 1
        print(f"{path.name}: {len(ds.cases)} cases, sha={dataset_sha256(path)[:16]}")
    print(f"holdout frozen sha256: {holdout_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
