"""The four evaluation strategies for the policy-evidence trust chain.

Each strategy turns one :class:`PolicyEvidenceEvaluationCase` into a
:class:`PolicyEvidenceStrategyResult` using the *real*
``SearchPolicyEvidenceTool`` (and, for the hybrid strategies, the real
``HybridConflictWorkflow``) over the controlled, in-memory corpus produced by
:mod:`corpus`.

The strategies are:

* ``retrieval_without_applicability`` -- run the policy-evidence search tool
  *without* a version provider.  No V2 references are emitted; only raw
  retrieval status is produced.  This isolates the retrieval layer.
* ``retrieval_with_applicability`` -- run the same tool *with* a version
  provider, so every hit is enriched with a page/version-aware V2 reference and
  a deterministic applicability verdict (the heart of the trust chain).
* ``hybrid_without_evidence_review`` -- run the full hybrid workflow with the
  policy-evidence tool registered but the final evidence-review node skipped.
* ``hybrid_full_evidence_review`` -- run the full hybrid workflow with the
  policy-evidence tool registered *and* the evidence-review node active.

Under the default Fake provider the semantic agent abstains, so the hybrid
strategies are an honest integration smoke test: they verify the workflow
accepts the policy-evidence tool, runs to completion and (for the full variant)
executes the evidence-review node.  The retrieval strategies need no model and
are fully deterministic.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from app.evaluation.semantic_conflicts.normalize import (
    EvalRequirementRelationService,
    NoEvidenceReviewWorkflow,
    stable_requirement_uuid,
)
from app.evaluation.semantic_conflicts.strategies import make_fake_llm_client
from app.schemas.hybrid_conflict import HybridWorkflowLimits
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.semantic_conflict import HybridAnalysisRequest
from app.services.hybrid_conflict_workflow import HybridConflictWorkflow
from app.services.policy_evidence import review_policy_evidence
from app.tools import ToolRegistry
from app.tools.completeness_tool import ValidateRequirementCompletenessTool
from app.tools.deterministic_relations_tool import AnalyzeDeterministicRelationsTool
from app.tools.policy_evidence_tool import (
    PolicyEvidenceOutput,
    SearchPolicyEvidenceArgs,
    SearchPolicyEvidenceTool,
)

from .corpus import EvalKnowledgeService, EvalVersionProvider
from .schemas import (
    PolicyEvidenceEvaluationCase,
    PolicyEvidenceStrategyResult,
)

if TYPE_CHECKING:
    pass


def _retrieval_result(
    case: PolicyEvidenceEvaluationCase,
    *,
    with_applicability: bool,
    output: PolicyEvidenceOutput,
) -> PolicyEvidenceStrategyResult:
    rejection_reasons: list[str] = []
    if with_applicability and output.policy_evidence:
        review = review_policy_evidence(list(output.policy_evidence))
        rejection_reasons = list(review.rejection_reasons)
    return PolicyEvidenceStrategyResult(
        strategy=(
            "retrieval_with_applicability"
            if with_applicability
            else "retrieval_without_applicability"
        ),
        case_id=case.case_id,
        case_type=case.case_type.value,
        query_jurisdiction_id=case.query.jurisdiction_id,
        status=output.status,
        hit_count=len(output.evidence),
        policy_evidence_count=len(output.policy_evidence),
        has_applicable_evidence=output.has_applicable_evidence,
        applicability_summary=dict(output.applicability_summary),
        rejection_reasons=rejection_reasons,
        simulated=False,
    )


async def run_retrieval(
    case: PolicyEvidenceEvaluationCase, *, with_applicability: bool
) -> PolicyEvidenceStrategyResult:
    service = EvalKnowledgeService(case.corpus)
    provider = EvalVersionProvider(case.policy_versions) if with_applicability else None
    tool = SearchPolicyEvidenceTool(service, version_provider=provider)

    args = SearchPolicyEvidenceArgs(
        query=case.query.query,
        jurisdiction_id=case.query.jurisdiction_id,
        scenario_type=case.query.scenario_type,
        effective_at=case.query.effective_at,
        top_k=case.query.top_k,
        version_id=case.query.version_id,
        exclude_statuses=case.query.exclude_statuses,
    )
    output = await tool.execute(args)
    return _retrieval_result(case, with_applicability=with_applicability, output=output)


def _build_controlled_requirements(
    case: PolicyEvidenceEvaluationCase,
) -> list[NormalizedRequirement]:
    """Two clearly unrelated requirements so the deterministic engine yields no relation.

    This keeps the hybrid run deterministic regardless of the case's policy
    corpus: the semantic agent (Fake) abstains and no real conflict is
    fabricated.  The workflow still wires and, for the full variant, runs the
    evidence-review node.
    """

    left_id = stable_requirement_uuid(case_id=case.case_id, req_id="EVAL-R1")
    right_id = stable_requirement_uuid(case_id=case.case_id, req_id="EVAL-R2")
    left = NormalizedRequirement(
        requirement_id=left_id,
        source_requirement_id=left_id,
        department="河道管理单位",
        scenario_type="河道巡检",
        raw_text="通过无人机对河道漂浮物进行日常巡检。",
    )
    right = NormalizedRequirement(
        requirement_id=right_id,
        source_requirement_id=right_id,
        department="园区运营单位",
        scenario_type="园区安防",
        raw_text="通过安防机器人对园区周界进行实时监控。",
    )
    return [left, right]


def _build_tool_registry(
    case: PolicyEvidenceEvaluationCase,
) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ValidateRequirementCompletenessTool())
    service = EvalKnowledgeService(case.corpus)
    provider = EvalVersionProvider(case.policy_versions)
    registry.register(SearchPolicyEvidenceTool(service, version_provider=provider))
    # The deterministic-relations tool is required by the workflow's
    # validate/analysis nodes; it serves the controlled requirements.
    registry.register(AnalyzeDeterministicRelationsTool(EvalRequirementRelationService([])))
    return registry


async def run_hybrid(
    case: PolicyEvidenceEvaluationCase, *, with_evidence_review: bool
) -> PolicyEvidenceStrategyResult:
    from app.agents.semantic_conflict_agent import SemanticConflictAgent

    normalized = _build_controlled_requirements(case)
    relation_service = EvalRequirementRelationService(normalized)
    registry = _build_tool_registry(case)
    llm_client = make_fake_llm_client()
    agent = SemanticConflictAgent(
        llm_client=llm_client,
        tool_registry=registry,
        model_name="fake-deterministic-v1",
        max_llm_calls=2,
        max_tool_calls=2,
        max_steps=4,
    )
    workflow_cls = HybridConflictWorkflow if with_evidence_review else NoEvidenceReviewWorkflow
    workflow = workflow_cls(
        relation_service=relation_service,
        tool_registry=registry,
        semantic_agent=agent,
        limits=HybridWorkflowLimits(
            max_llm_calls=2,
            max_tool_calls=2,
            max_workflow_steps=8,
            max_revision_count=1,
        ),
    )
    response = await workflow.analyze(
        HybridAnalysisRequest(
            requirement_ids=[nr.requirement_id for nr in normalized],
            enable_semantic_analysis=True,
            enable_policy_evidence=True,
            max_llm_calls=2,
            max_tool_calls=2,
            require_human_confirmation=True,
        )
    )
    strategy = (
        "hybrid_full_evidence_review" if with_evidence_review else "hybrid_without_evidence_review"
    )
    return PolicyEvidenceStrategyResult(
        strategy=strategy,
        case_id=case.case_id,
        case_type=case.case_type.value,
        query_jurisdiction_id=case.query.jurisdiction_id,
        tool_registered=True,
        evidence_review_present=response.evidence_review is not None,
        final_status=response.final_status.value,
        notes=[f"workflow_steps_used={response.workflow_steps_used}"],
        simulated=True,
    )


_KNOWN_STRATEGIES: tuple[str, ...] = (
    "retrieval_without_applicability",
    "retrieval_with_applicability",
    "hybrid_without_evidence_review",
    "hybrid_full_evidence_review",
)


async def run_strategy(
    name: str,
    case: PolicyEvidenceEvaluationCase,
) -> PolicyEvidenceStrategyResult:
    if name not in _KNOWN_STRATEGIES:
        raise ValueError(f"unknown policy-evidence strategy: {name}")
    if name == "retrieval_without_applicability":
        return await run_retrieval(case, with_applicability=False)
    if name == "retrieval_with_applicability":
        return await run_retrieval(case, with_applicability=True)
    if name == "hybrid_without_evidence_review":
        return await run_hybrid(case, with_evidence_review=False)
    return await run_hybrid(case, with_evidence_review=True)


def known_strategies() -> tuple[str, ...]:
    return _KNOWN_STRATEGIES


def now_utc() -> datetime:
    return datetime.now(UTC)
