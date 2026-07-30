"""Tool: search_policy_evidence (Phase 4A upgrade).

Reuses the existing filter-first hybrid retrieval + reranker. Never builds a
second retrieval system. Returns scoped :class:`EvidenceReference` objects
(legacy), their scores, and an explicit statement about whether evidence is
sufficient.

When a :class:`PolicyVersionProvider` is injected, the tool additionally emits
page/version-aware :class:`EvidenceReferenceV2` objects, each annotated with a
deterministic :class:`PolicyApplicability` verdict and an explicit locator
(page when available, otherwise ``unavailable`` -- never a fabricated page).
This is the Phase 4A trust chain: region/date/version filtering plus stable
citations.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import DataClassification, EvidenceReference
from app.schemas.policy_evidence import ApplicabilityStatus, EvidenceReferenceV2
from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.retrieval import RetrievalQuery, RetrievalResponse
from app.services.knowledge import KnowledgeRetrievalError, KnowledgeRetrievalService
from app.services.policy_applicability import query_context_from_jurisdiction_id
from app.services.policy_evidence import (
    MIN_SUPPORT_SCORE,
    PolicyVersionProvider,
    build_evidence_reference_v2,
)
from app.tools import BaseTool, ToolExecutionError

# Score at or above which a single hit is considered "sufficient" supporting
# evidence for a policy claim. Conservative on purpose.
_SUFFICIENT_SCORE_THRESHOLD = 0.5


class SearchPolicyEvidenceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    scenario_type: str = Field(min_length=1, max_length=128)
    effective_at: date | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    permission_tags: list[str] | None = Field(default=None)
    allowed_classifications: list[str] | None = Field(default=None)
    # Phase 4A: restrict to a concrete version / exclude lifecycle statuses.
    version_id: str | None = Field(default=None, max_length=128)
    exclude_statuses: list[str] | None = Field(default=None)


class PolicyEvidenceOutput(AnalysisModel):
    query: str
    evidence: list[EvidenceReference] = Field(default_factory=list)
    scores: list[float] = Field(default_factory=list)
    has_sufficient_evidence: bool = False
    status: str = Field(min_length=1, max_length=32)  # found / insufficient / none
    top_score: float | None = None
    retrieval_mode: str = "hybrid"
    # Phase 4A page/version-aware references (populated only when a provider
    # is injected; empty otherwise so legacy behaviour is preserved).
    policy_evidence: list[EvidenceReferenceV2] = Field(default_factory=list)
    has_applicable_evidence: bool = False
    applicability_summary: dict[str, int] = Field(default_factory=dict)


class SearchPolicyEvidenceTool(BaseTool[SearchPolicyEvidenceArgs, PolicyEvidenceOutput]):
    name = "search_policy_evidence"
    description = (
        "在已索引的公开/合成政策知识库中按地区、场景、有效期和权限过滤优先检索政策证据。"
        "返回证据引用、检索分数以及证据是否充分的明确状态。"
        "注入版本提供者时，额外返回带页码定位与适用性判定的 EvidenceReferenceV2。"
    )
    args_schema = SearchPolicyEvidenceArgs

    def __init__(
        self,
        service: KnowledgeRetrievalService,
        *,
        version_provider: PolicyVersionProvider | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._service = service
        self._version_provider = version_provider

    async def execute(self, args: SearchPolicyEvidenceArgs) -> PolicyEvidenceOutput:
        from datetime import UTC, datetime

        as_of = args.effective_at or datetime.now(UTC).date()
        allowed = args.allowed_classifications or [
            DataClassification.PUBLIC,
            DataClassification.SYNTHETIC,
        ]
        allowed_classes = [DataClassification(c) for c in allowed]
        permission_tags = args.permission_tags or ["public"]
        try:
            response: RetrievalResponse = await self._service.search(
                RetrievalQuery(
                    query=args.query,
                    jurisdiction_id=args.jurisdiction_id,
                    department_id=None,
                    scenario_type=args.scenario_type,
                    as_of=as_of,
                    allowed_classifications=allowed_classes,
                    permission_tags=permission_tags,
                    limit=args.top_k,
                )
            )
        except KnowledgeRetrievalError as exc:
            raise ToolExecutionError(
                code=exc.code, message=exc.message, status_code=exc.status_code
            ) from exc

        evidence = [hit.evidence for hit in response.results]
        scores = [hit.final_score for hit in response.results]
        top_score = max(scores) if scores else None
        if not evidence:
            status = "none"
            sufficient = False
        elif top_score is not None and top_score >= _SUFFICIENT_SCORE_THRESHOLD:
            status = "found"
            sufficient = True
        else:
            status = "insufficient"
            sufficient = False

        policy_evidence: list[EvidenceReferenceV2] = []
        has_applicable_evidence = False
        if self._version_provider is not None:
            ctx = query_context_from_jurisdiction_id(args.jurisdiction_id, as_of)
            excluded = set(args.exclude_statuses or [])
            for hit in response.results:
                ref = build_evidence_reference_v2(
                    hit, self._version_provider, ctx, min_support_score=MIN_SUPPORT_SCORE
                )
                if args.version_id and ref.version_id != args.version_id:
                    continue
                if excluded and ref.policy_status.value in excluded:
                    continue
                policy_evidence.append(ref)
                if ref.applicability.status is ApplicabilityStatus.APPLICABLE:
                    has_applicable_evidence = True

        summary: dict[str, int] = {}
        for ref in policy_evidence:
            key = ref.applicability.status.value
            summary[key] = summary.get(key, 0) + 1

        return PolicyEvidenceOutput(
            query=args.query,
            evidence=evidence,
            scores=scores,
            has_sufficient_evidence=sufficient,
            status=status,
            top_score=top_score,
            retrieval_mode=response.retrieval_mode,
            policy_evidence=policy_evidence,
            has_applicable_evidence=has_applicable_evidence,
            applicability_summary=summary,
        )

    def _input_summary(self, args: SearchPolicyEvidenceArgs) -> str:
        return (
            f"policy evidence query over jurisdiction={args.jurisdiction_id}, "
            f"scenario={args.scenario_type}, top_k={args.top_k}"
        )

    def _output_summary(self, args: SearchPolicyEvidenceArgs, output: PolicyEvidenceOutput) -> str:
        return (
            f"{len(output.evidence)} evidence hit(s); status={output.status}; "
            f"top_score={output.top_score}; v2={len(output.policy_evidence)}"
        )
