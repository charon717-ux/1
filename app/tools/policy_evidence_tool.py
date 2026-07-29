"""Tool: search_policy_evidence.

Reuses the existing filter-first hybrid retrieval + reranker. Never builds a
second retrieval system. Returns scoped :class:`EvidenceReference` objects,
their scores, and an explicit statement about whether evidence is sufficient.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import DataClassification, EvidenceReference
from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.retrieval import RetrievalQuery, RetrievalResponse
from app.services.knowledge import KnowledgeRetrievalError, KnowledgeRetrievalService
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


class PolicyEvidenceOutput(AnalysisModel):
    query: str
    evidence: list[EvidenceReference] = Field(default_factory=list)
    scores: list[float] = Field(default_factory=list)
    has_sufficient_evidence: bool = False
    status: str = Field(min_length=1, max_length=32)  # found / insufficient / none
    top_score: float | None = None
    retrieval_mode: str = "hybrid"


class SearchPolicyEvidenceTool(BaseTool[SearchPolicyEvidenceArgs, PolicyEvidenceOutput]):
    name = "search_policy_evidence"
    description = (
        "在已索引的公开/合成政策知识库中按地区、场景、有效期和权限过滤优先检索政策证据。"
        "返回证据引用、检索分数以及证据是否充分的明确状态。"
    )
    args_schema = SearchPolicyEvidenceArgs

    def __init__(
        self,
        service: KnowledgeRetrievalService,
        *,
        timeout_seconds: float = 15.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._service = service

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
        return PolicyEvidenceOutput(
            query=args.query,
            evidence=evidence,
            scores=scores,
            has_sufficient_evidence=sufficient,
            status=status,
            top_score=top_score,
            retrieval_mode=response.retrieval_mode,
        )

    def _input_summary(self, args: SearchPolicyEvidenceArgs) -> str:
        return (
            f"policy evidence query over jurisdiction={args.jurisdiction_id}, "
            f"scenario={args.scenario_type}, top_k={args.top_k}"
        )

    def _output_summary(self, args: SearchPolicyEvidenceArgs, output: PolicyEvidenceOutput) -> str:
        return (
            f"{len(output.evidence)} evidence hit(s); status={output.status}; "
            f"top_score={output.top_score}"
        )
