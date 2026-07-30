"""The four evaluation strategies and their shared execution context.

Each strategy turns one :class:`SemanticEvaluationCase` into a
:class:`StrategyResult` using the *real* components (deterministic engine,
semantic gate, semantic agent, hybrid workflow) on the controlled, in-memory
normalized requirements produced by :mod:`normalize`.

The strategies are:

* ``deterministic_only`` — phase-2 deterministic engine only;
* ``llm_direct`` — LLM judges every requirement pair directly (no rules, no
  tools, no policy retrieval);
* ``hybrid_without_evidence_review`` — full kernel + gate + agent + tools but
  the final evidence-review node is skipped;
* ``hybrid_full`` — the complete hybrid workflow.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from app.evaluation.semantic_conflicts.normalize import (
    EvalRequirementRelationService,
    NoEvidenceReviewWorkflow,
)
from app.evaluation.semantic_conflicts.schemas import (
    PredictedRelation,
    StrategyResult,
    StrategyUsage,
)
from app.llm.base import LLMClient
from app.llm.fake import FakeLLMClient
from app.prompts.semantic_conflict_v1 import PROMPT_VERSION
from app.schemas.hybrid_conflict import WORKFLOW_VERSION
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import ConflictAnalysisRequest, RelationType
from app.schemas.semantic_conflict import (
    CONCRETE_SEMANTIC_RELATIONS,
    HybridAnalysisRequest,
    SemanticConflictDecision,
    SemanticRelationType,
)
from app.services.hybrid_conflict_workflow import HybridConflictWorkflow
from app.tools import ToolRegistry
from app.tools.completeness_tool import ValidateRequirementCompletenessTool
from app.tools.deterministic_relations_tool import AnalyzeDeterministicRelationsTool

if TYPE_CHECKING:
    from app.evaluation.semantic_conflicts.schemas import SemanticEvaluationCase

#: Canonical (semantic) relation type for every phase-2 deterministic type.
RELATION_TYPE_TO_SEMANTIC: dict[RelationType, SemanticRelationType] = {
    RelationType.DUPLICATE: SemanticRelationType.SEMANTIC_DUPLICATE,
    RelationType.OBJECTIVE_CONFLICT: SemanticRelationType.OBJECTIVE_CONFLICT,
    RelationType.DEPENDENCY: SemanticRelationType.IMPLICIT_DEPENDENCY,
    RelationType.RESPONSIBILITY_CONFLICT: SemanticRelationType.RESPONSIBILITY_AMBIGUITY,
    RelationType.POLICY_CONFLICT: SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
    RelationType.SPATIAL_CONFLICT: SemanticRelationType.OBJECTIVE_CONFLICT,
    RelationType.TEMPORAL_CONFLICT: SemanticRelationType.OBJECTIVE_CONFLICT,
    RelationType.RESOURCE_CONFLICT: SemanticRelationType.OBJECTIVE_CONFLICT,
}

FAKE_ABSTAIN_RESPONSE = json.dumps(
    {"action": "ABSTAIN", "abstention_reason": "fake-simulation-inert"}
)


@dataclass
class StrategyContext:
    """Everything a strategy needs to run one case."""

    normalized: list[NormalizedRequirement]
    id_map: dict[str, str]  # friendly requirement id -> stable uuid string
    service: EvalRequirementRelationService
    llm_client: LLMClient
    provider: str
    model: str
    prompt_version: str
    simulated: bool
    engine_versions: dict[str, str]
    max_llm_calls: int
    max_tool_calls: int
    enable_policy_evidence: bool


@runtime_checkable
class EvaluationStrategy(Protocol):
    name: str

    async def run_case(
        self, case: SemanticEvaluationCase, ctx: StrategyContext
    ) -> StrategyResult: ...


def _usage_from_tokens(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    total_tokens: int | None,
    latency_ms: int,
    est_cost: float | None,
    currency: str | None,
    is_estimate: bool,
    *,
    available: bool,
) -> StrategyUsage:
    return StrategyUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency_ms=latency_ms,
        estimated_cost=est_cost,
        cost_currency=currency,
        cost_is_estimate=is_estimate,
        available=available,
    )


def _build_tool_registry(ctx: StrategyContext) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ValidateRequirementCompletenessTool())
    registry.register(AnalyzeDeterministicRelationsTool(ctx.service))
    # Policy-evidence retrieval needs a knowledge service; the offline harness
    # does not wire one, so the tool is intentionally omitted and evidence
    # metrics under Fake are reported as a known limitation.
    return registry


def _tool_names_from_response(response: object) -> list[str]:
    names: list[str] = []
    for trace in getattr(response, "node_traces", []) or []:
        for record in getattr(trace, "tool_records", []) or []:
            names.append(record.tool_name)
    for record in getattr(response, "agent_trace", []) or []:
        names.append(record.tool_name)
    return names


def _friendly_map(ctx: StrategyContext) -> dict[str, str]:
    """uuid string -> friendly requirement id (falls back to identity)."""

    return {uuid: friendly_id for friendly_id, uuid in ctx.id_map.items()}


def _sorted_pair(left: str, right: str) -> tuple[str, str]:
    first, second = sorted((left, right))
    return (first, second)


def _collect_decisions(
    decisions: list[SemanticConflictDecision],
    friendly: dict[str, str],
) -> tuple[list[PredictedRelation], set[tuple[str, str]], set[tuple[str, str]], int, int]:
    """Split semantic decisions into concrete/abstained/no_relation + counts.

    Requirement ids are translated back to the dataset's friendly ids so
    downstream metric matching compares like with like.
    """

    concrete: list[PredictedRelation] = []
    abstained: set[tuple[str, str]] = set()
    no_relation: set[tuple[str, str]] = set()
    evidence_ref_count = 0
    unsupported_claims = 0
    for decision in decisions:
        left = friendly.get(decision.left_requirement_id, decision.left_requirement_id)
        right = friendly.get(decision.right_requirement_id, decision.right_requirement_id)
        pair = _sorted_pair(left, right)
        evidence_ref_count += len(getattr(decision, "evidence_refs", []) or [])
        rtype = decision.relation_type
        if rtype is SemanticRelationType.NO_RELATION:
            no_relation.add(pair)
            continue
        if decision.abstained or rtype is SemanticRelationType.INSUFFICIENT_INFORMATION:
            abstained.add(pair)
            continue
        if rtype is SemanticRelationType.POTENTIAL_POLICY_CONFLICT:
            if not getattr(decision, "evidence_sufficient", False) and not getattr(
                decision, "evidence_refs", []
            ):
                unsupported_claims += 1
        if rtype in CONCRETE_SEMANTIC_RELATIONS:
            concrete.append(
                PredictedRelation(
                    left_requirement_id=left,
                    right_requirement_id=right,
                    relation_type=rtype,
                    judgment_source="llm",
                    requires_human_review=getattr(decision, "requires_human_review", False),
                    requires_policy_evidence=rtype
                    is SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
                    evidence_ref_count=len(getattr(decision, "evidence_refs", []) or []),
                )
            )
    return concrete, abstained, no_relation, evidence_ref_count, unsupported_claims


async def _run_deterministic_only(
    case: SemanticEvaluationCase, ctx: StrategyContext
) -> StrategyResult:
    uuids = [ctx.id_map[r.id] for r in case.requirements]
    friendly = _friendly_map(ctx)
    response = await ctx.service.analyze(ConflictAnalysisRequest(requirement_ids=uuids))
    predicted: list[PredictedRelation] = []
    for rel in response.relations:
        canonical = RELATION_TYPE_TO_SEMANTIC.get(rel.relation_type)
        if canonical is None:
            continue  # unary findings (information_gap) are not pair relations
        raw_left, raw_right = rel.requirement_ids
        left = friendly.get(str(raw_left), str(raw_left))
        right = friendly.get(str(raw_right), str(raw_right))
        predicted.append(
            PredictedRelation(
                left_requirement_id=left,
                right_requirement_id=right,
                relation_type=canonical,
                judgment_source=rel.judgment_source.value,
                requires_human_review=rel.requires_human_review,
                requires_policy_evidence=canonical
                is SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
            )
        )
    return StrategyResult(
        strategy="deterministic_only",
        case_id=case.case_id,
        predicted_relations=predicted,
        tool_calls=[],
        llm_calls_used=0,
        candidate_pairs=[],
        final_status="completed",
        error_code=None,
        usage=_usage_from_tokens(None, None, None, 0, None, None, False, available=False),
        provider=ctx.provider,
        model=ctx.model,
        prompt_version=None,
        engine_versions=ctx.engine_versions,
        simulated=ctx.simulated,
    )


async def _run_llm_direct(case: SemanticEvaluationCase, ctx: StrategyContext) -> StrategyResult:
    from app.agents.semantic_conflict_agent import SemanticConflictAgent

    registry = ToolRegistry()  # intentionally empty: llm_direct uses no tools
    agent = SemanticConflictAgent(
        llm_client=ctx.llm_client,
        tool_registry=registry,
        model_name=ctx.model,
        max_llm_calls=max(1, min(2, ctx.max_llm_calls)),
        max_tool_calls=0,
        max_steps=4,
    )
    normalized = ctx.normalized
    friendly = _friendly_map(ctx)
    decisions: list[SemanticConflictDecision] = []
    llm_calls_used = 0
    sum_prompt = 0
    sum_completion = 0
    usage_seen = False
    all_pairs: list[tuple[str, str]] = []
    for i in range(len(normalized)):
        for j in range(i + 1, len(normalized)):
            left_uuid = str(normalized[i].requirement_id)
            right_uuid = str(normalized[j].requirement_id)
            all_pairs.append(
                _sorted_pair(
                    friendly.get(left_uuid, left_uuid), friendly.get(right_uuid, right_uuid)
                )
            )
            decision, _records, usage = await agent.analyze_pair(
                normalized[i], normalized[j], deterministic_context=""
            )
            decisions.append(decision)
            llm_calls_used += usage.call_count
            if usage.prompt_tokens is not None or usage.completion_tokens is not None:
                usage_seen = True
                sum_prompt += usage.prompt_tokens or 0
                sum_completion += usage.completion_tokens or 0
    concrete, abstained, no_relation, evidence_ref_count, unsupported = _collect_decisions(
        decisions, friendly
    )
    return StrategyResult(
        strategy="llm_direct",
        case_id=case.case_id,
        predicted_relations=concrete,
        abstained_pairs=sorted(abstained),
        no_relation_pairs=sorted(no_relation),
        tool_calls=[],
        llm_calls_used=llm_calls_used,
        candidate_pairs=sorted(all_pairs),
        evidence_ref_count=evidence_ref_count,
        unsupported_claims=unsupported,
        notes=["llm_direct evaluates every pair without gate or tools"],
        final_status="completed",
        error_code=None,
        usage=(
            _usage_from_tokens(
                sum_prompt,
                sum_completion,
                sum_prompt + sum_completion,
                0,
                None,
                None,
                False,
                available=True,
            )
            if usage_seen
            else _usage_from_tokens(None, None, None, 0, None, None, False, available=False)
        ),
        provider=ctx.provider,
        model=ctx.model,
        prompt_version=ctx.prompt_version,
        engine_versions=ctx.engine_versions,
        simulated=ctx.simulated,
    )


async def _run_hybrid(
    case: SemanticEvaluationCase, ctx: StrategyContext, *, with_evidence_review: bool
) -> StrategyResult:
    from app.agents.semantic_conflict_agent import SemanticConflictAgent
    from app.schemas.hybrid_conflict import HybridWorkflowLimits

    registry = _build_tool_registry(ctx)
    agent = SemanticConflictAgent(
        llm_client=ctx.llm_client,
        tool_registry=registry,
        model_name=ctx.model,
        max_llm_calls=max(1, min(2, ctx.max_llm_calls)),
        max_tool_calls=max(0, min(2, ctx.max_tool_calls)),
        max_steps=4,
    )
    workflow_cls = HybridConflictWorkflow if with_evidence_review else NoEvidenceReviewWorkflow
    workflow = workflow_cls(
        relation_service=ctx.service,
        tool_registry=registry,
        semantic_agent=agent,
        limits=HybridWorkflowLimits(
            max_llm_calls=ctx.max_llm_calls,
            max_tool_calls=ctx.max_tool_calls,
            max_workflow_steps=8,
            max_revision_count=1,
        ),
    )
    uuids = [ctx.id_map[r.id] for r in case.requirements]
    response = await workflow.analyze(
        HybridAnalysisRequest(
            requirement_ids=uuids,
            enable_semantic_analysis=True,
            enable_policy_evidence=ctx.enable_policy_evidence,
            max_llm_calls=ctx.max_llm_calls,
            max_tool_calls=ctx.max_tool_calls,
            require_human_confirmation=True,
        )
    )

    friendly = _friendly_map(ctx)
    predicted: list[PredictedRelation] = []
    for rel in response.merged_relations:
        try:
            phase2 = RelationType(str(rel.get("relation_type")))
        except ValueError:
            continue
        canonical = RELATION_TYPE_TO_SEMANTIC.get(phase2)
        if canonical is None:
            continue
        raw_ids = rel.get("requirement_ids")
        if not isinstance(raw_ids, (list, tuple)) or len(raw_ids) != 2:
            continue
        left = friendly.get(str(raw_ids[0]), str(raw_ids[0]))
        right = friendly.get(str(raw_ids[1]), str(raw_ids[1]))
        evidence_values = rel.get("evidence_values")
        evidence_count = 0
        if isinstance(evidence_values, dict):
            raw_count = evidence_values.get("evidence_ref_count", 0)
            if isinstance(raw_count, (int, float)):
                evidence_count = int(raw_count)
        predicted.append(
            PredictedRelation(
                left_requirement_id=left,
                right_requirement_id=right,
                relation_type=canonical,
                judgment_source=str(rel.get("judgment_source", "unknown")),
                requires_human_review=bool(rel.get("requires_human_review", False)),
                requires_policy_evidence=canonical
                is SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
                evidence_ref_count=evidence_count,
            )
        )

    _concrete, abstained, no_relation, evidence_ref_count, unsupported = _collect_decisions(
        list(response.semantic_decisions), friendly
    )
    # Evidence-review node may additionally flag unsupported policy claims.
    review = getattr(response, "evidence_review", None)
    if review is not None and getattr(review, "policy_conflict_without_evidence", False):
        unsupported += 1

    usage = response.usage
    tokens_available = any(
        getattr(usage, field) is not None
        for field in ("prompt_tokens", "completion_tokens", "total_tokens")
    )
    candidate_pairs = sorted(
        _sorted_pair(
            friendly.get(pair.left_id, pair.left_id),
            friendly.get(pair.right_id, pair.right_id),
        )
        for pair in response.semantic_candidates
    )
    notes = [f"workflow_steps_used={response.workflow_steps_used}"]
    if response.notes:
        notes.extend(str(note) for note in response.notes)
    return StrategyResult(
        strategy="hybrid_full" if with_evidence_review else "hybrid_without_evidence_review",
        case_id=case.case_id,
        predicted_relations=predicted,
        abstained_pairs=sorted(abstained),
        no_relation_pairs=sorted(no_relation),
        tool_calls=_tool_names_from_response(response),
        llm_calls_used=response.llm_calls_used,
        candidate_pairs=candidate_pairs,
        evidence_ref_count=evidence_ref_count,
        unsupported_claims=unsupported,
        notes=notes,
        final_status=response.final_status.value,
        error_code=response.error_code,
        usage=_usage_from_tokens(
            usage.prompt_tokens,
            usage.completion_tokens,
            usage.total_tokens,
            latency_ms=0,
            est_cost=getattr(usage, "est_cost_usd", None),
            currency="USD" if getattr(usage, "est_cost_usd", None) is not None else None,
            is_estimate=getattr(usage, "est_cost_usd", None) is not None,
            available=tokens_available,
        ),
        provider=ctx.provider,
        model=ctx.model,
        prompt_version=response.prompt_version,
        engine_versions=dict(response.engine_versions),
        simulated=ctx.simulated,
    )


_STRATEGY_RUNNERS: dict[
    str,
    Callable[
        [SemanticEvaluationCase, StrategyContext],
        Coroutine[object, object, StrategyResult],
    ],
] = {
    "deterministic_only": _run_deterministic_only,
    "llm_direct": _run_llm_direct,
    "hybrid_without_evidence_review": lambda case, ctx: _run_hybrid(
        case, ctx, with_evidence_review=False
    ),
    "hybrid_full": lambda case, ctx: _run_hybrid(case, ctx, with_evidence_review=True),
}


async def run_strategy(
    name: str, case: SemanticEvaluationCase, ctx: StrategyContext
) -> StrategyResult:
    """Dispatch to the named strategy runner and await it."""

    if name not in _STRATEGY_RUNNERS:
        raise ValueError(f"unknown strategy: {name}")
    return await _STRATEGY_RUNNERS[name](case, ctx)


def build_strategy_context(
    case: SemanticEvaluationCase,
    *,
    normalized: list[NormalizedRequirement],
    id_map: dict[str, str],
    llm_client: LLMClient,
    provider: str,
    model: str,
    simulated: bool,
    max_llm_calls: int = 3,
    max_tool_calls: int = 6,
    enable_policy_evidence: bool = False,
) -> StrategyContext:
    service = EvalRequirementRelationService(normalized)
    engine_version = "deterministic-engine-v1"
    return StrategyContext(
        normalized=normalized,
        id_map=id_map,
        service=service,
        llm_client=llm_client,
        provider=provider,
        model=model,
        prompt_version=PROMPT_VERSION,
        simulated=simulated,
        engine_versions={
            "deterministic": engine_version,
            "hybrid_workflow": WORKFLOW_VERSION,
            "prompt": PROMPT_VERSION,
        },
        max_llm_calls=max_llm_calls,
        max_tool_calls=max_tool_calls,
        enable_policy_evidence=enable_policy_evidence,
    )


def make_fake_llm_client() -> FakeLLMClient:
    return FakeLLMClient(default_response=FAKE_ABSTAIN_RESPONSE)
