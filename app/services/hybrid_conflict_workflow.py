"""LangGraph hybrid conflict workflow (phase 3).

Nine-node graph::

    load_requirements -> validate_completeness -> deterministic_analysis
        -> semantic_gate -> [semantic_analysis] -> merge_relations
        -> evidence_review -> generate_coordination_suggestions
        -> route_to_confirmation

Contract highlights:

* the deterministic result is the stable baseline — semantic failures, budget
  exhaustion and single-tool failures only *degrade* the semantic layer and
  never delete deterministic relations;
* one global budget (``HybridWorkflowLimits``) bounds workflow steps, LLM
  calls and tool calls; exhaustion routes to a safe exit, never an HTTP 500;
* security scanning reuses :class:`PromptInjectionDetector` — user input is
  scanned before any LLM/tool call, tool outputs and policy evidence are
  scanned before being trusted; hits lead to ``manual_intervention_required``;
* ``final_status`` (business state) is strictly separated from ``error_code``
  (only set when the workflow truly failed);
* every node leaves a truthful, redacted :class:`NodeTrace`.
"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from app.agents.review_agent import FORBIDDEN_CLAIMS
from app.agents.semantic_conflict_agent import SemanticConflictAgent
from app.schemas.hybrid_conflict import (
    WORKFLOW_VERSION,
    HybridWorkflowErrorCode,
    HybridWorkflowLimits,
    HybridWorkflowResponse,
    NodeTrace,
    NodeTraceStatus,
)
from app.schemas.policy_evidence import (
    EvidenceReviewFinding as PolicyEvidenceFinding,
)
from app.schemas.policy_evidence import (
    EvidenceReviewResult as PolicyEvidenceReviewResult,
)
from app.schemas.policy_evidence import (
    EvidenceSupportStatus,
)
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
)
from app.schemas.semantic_conflict import (
    EvidenceReviewCode,
    EvidenceReviewFinding,
    EvidenceReviewResult,
    FinalStatus,
    HybridAnalysisRequest,
    RequirementPair,
    SemanticConflictDecision,
    SemanticGateResult,
    SemanticRelationType,
    TokenUsage,
    ToolExecutionRecord,
)
from app.security.content import PromptInjectionDetector
from app.semantic_gate import SemanticAnalysisGate, has_implicit_dependency_signal
from app.services.coordination_suggestions import generate_coordination_suggestions
from app.services.policy_evidence import review_policy_evidence
from app.services.relation_merge import MergeResult, merge_relations
from app.services.requirement_relation_service import (
    RequirementRelationError,
    RequirementRelationService,
    summarize_relations,
)
from app.tools import ToolExecutionError, ToolRegistry
from app.tools.completeness_tool import CompletenessOutput

#: Nodes counted against ``max_workflow_steps`` (the loopable segment).
#: The linear prefix (load/completeness/deterministic) cannot loop and is
#: bounded by the LangGraph ``recursion_limit`` instead.
_BUDGETED_NODES = frozenset(
    {
        "semantic_gate",
        "semantic_analysis",
        "merge_relations",
        "evidence_review",
        "generate_coordination_suggestions",
    }
)


def _review_requires_human_review(
    legacy_findings: bool, policy_review: PolicyEvidenceReviewResult | None
) -> bool:
    """Combine the legacy findings flag with the Phase 4A review flag."""
    if policy_review is None:
        return legacy_findings
    return legacy_findings or policy_review.requires_human_review


def _merge_policy_evidence_reviews(
    reviews: list[PolicyEvidenceReviewResult],
) -> PolicyEvidenceReviewResult | None:
    """Merge per-decision Phase 4A reviews into one summary (or ``None``)."""
    if not reviews:
        return None
    findings: list[PolicyEvidenceFinding] = []
    applicable = 0
    uncertain = 0
    rejected = 0
    rejection_reasons: set[str] = set()
    requires_human_review = False
    force_abstention = False
    any_supported = False
    for r in reviews:
        findings.extend(r.findings)
        applicable += r.applicable_count
        uncertain += r.uncertain_count
        rejected += r.rejected_count
        rejection_reasons.update(r.rejection_reasons)
        requires_human_review = requires_human_review or r.requires_human_review
        force_abstention = force_abstention or r.force_abstention
        any_supported = any_supported or (r.support_status.value == "supported")
    return PolicyEvidenceReviewResult(
        approved=(rejected == 0),
        support_status=(
            EvidenceSupportStatus.SUPPORTED if any_supported else EvidenceSupportStatus.UNVERIFIABLE
        ),
        findings=findings,
        applicable_count=applicable,
        uncertain_count=uncertain,
        rejected_count=rejected,
        rejection_reasons=sorted(rejection_reasons),
        requires_human_review=requires_human_review,
        force_abstention=force_abstention,
    )


class HybridWorkflowState(TypedDict, total=False):
    request: HybridAnalysisRequest
    normalized: list[NormalizedRequirement]
    deterministic: ConflictAnalysisResponse
    completeness_gaps: list[str]
    completeness_blocking: list[str]
    gate_result: SemanticGateResult
    decisions: list[SemanticConflictDecision]
    agent_records: list[ToolExecutionRecord]
    usage: TokenUsage
    merge_result: MergeResult
    review: EvidenceReviewResult
    # Phase 4A: the merged policy-evidence review is accumulated across revision
    # passes so the audit trail survives the downgrade (which clears the V2 refs
    # from the offending decision). Legacy phase-3 runs never set this.
    policy_review_accumulated: PolicyEvidenceReviewResult | None
    suggestions: list[Any]
    traces: list[NodeTrace]
    llm_calls: int
    tool_calls: int
    steps: int
    revision_count: int
    notes: list[str]
    security_flags: list[str]
    error_code: str | None
    failed_message: str | None
    route: str


class HybridConflictWorkflow:
    """Bounded LangGraph workflow combining rule engine and semantic agent."""

    graph_name = WORKFLOW_VERSION

    def __init__(
        self,
        *,
        relation_service: RequirementRelationService,
        tool_registry: ToolRegistry,
        semantic_agent: SemanticConflictAgent | None = None,
        gate: SemanticAnalysisGate | None = None,
        limits: HybridWorkflowLimits | None = None,
        injection_detector: PromptInjectionDetector | None = None,
    ) -> None:
        self._relation_service = relation_service
        self._tools = tool_registry
        self._agent = semantic_agent
        self._gate = gate or SemanticAnalysisGate()
        self._limits = limits or HybridWorkflowLimits()
        self._injection = injection_detector or PromptInjectionDetector()
        self._graph: Any = self._build_graph()

    # ------------------------------------------------------------------ #
    # graph assembly
    # ------------------------------------------------------------------ #
    def _build_graph(self) -> Any:
        builder = StateGraph(HybridWorkflowState)
        builder.add_node("load_requirements", self._load_requirements)
        builder.add_node("validate_completeness", self._validate_completeness)
        builder.add_node("deterministic_analysis", self._deterministic_analysis)
        builder.add_node("semantic_gate", self._semantic_gate)
        builder.add_node("semantic_analysis", self._semantic_analysis)
        builder.add_node("merge_relations", self._merge_relations)
        builder.add_node("evidence_review", self._evidence_review)
        builder.add_node(
            "generate_coordination_suggestions", self._generate_coordination_suggestions
        )
        builder.add_node("route_to_confirmation", self._route_to_confirmation)

        builder.add_edge(START, "load_requirements")
        builder.add_conditional_edges(
            "load_requirements",
            self._route,
            {
                "validate_completeness": "validate_completeness",
                "finalize": "route_to_confirmation",
            },
        )
        builder.add_conditional_edges(
            "validate_completeness",
            self._route,
            {
                "deterministic_analysis": "deterministic_analysis",
                "finalize": "route_to_confirmation",
            },
        )
        builder.add_conditional_edges(
            "deterministic_analysis",
            self._route,
            {"semantic_gate": "semantic_gate", "finalize": "route_to_confirmation"},
        )
        builder.add_conditional_edges(
            "semantic_gate",
            self._route,
            {
                "semantic_analysis": "semantic_analysis",
                "merge_relations": "merge_relations",
                "finalize": "route_to_confirmation",
            },
        )
        builder.add_edge("semantic_analysis", "merge_relations")
        builder.add_conditional_edges(
            "merge_relations",
            self._route,
            {"evidence_review": "evidence_review", "finalize": "route_to_confirmation"},
        )
        builder.add_conditional_edges(
            "evidence_review",
            self._route,
            {
                "merge_relations": "merge_relations",
                "generate_coordination_suggestions": "generate_coordination_suggestions",
                "finalize": "route_to_confirmation",
            },
        )
        builder.add_edge("generate_coordination_suggestions", "route_to_confirmation")
        builder.add_edge("route_to_confirmation", END)
        return builder.compile()

    @staticmethod
    def _route(state: HybridWorkflowState) -> str:
        return state.get("route", "finalize")

    # ------------------------------------------------------------------ #
    # public entrypoint
    # ------------------------------------------------------------------ #
    async def analyze(self, request: HybridAnalysisRequest) -> HybridWorkflowResponse:
        limits = self._effective_limits(request)
        initial: HybridWorkflowState = {
            "request": request,
            "traces": [],
            "decisions": [],
            "agent_records": [],
            "usage": TokenUsage.empty(),
            "llm_calls": 0,
            "tool_calls": 0,
            "steps": 0,
            "revision_count": 0,
            "notes": [],
            "security_flags": [],
            "error_code": None,
            "failed_message": None,
        }
        recursion_limit = 12 + limits.max_revision_count * 2
        try:
            final_state = await asyncio.wait_for(
                self._graph.ainvoke(initial, config={"recursion_limit": recursion_limit}),
                timeout=limits.workflow_timeout_seconds,
            )
        except TimeoutError:
            return self._response(
                initial,
                limits,
                final_status=FinalStatus.FAILED,
                error_code=HybridWorkflowErrorCode.WORKFLOW_TIMEOUT.value,
            )
        state = cast(HybridWorkflowState, final_state)
        return self._response(
            state,
            limits,
            final_status=self._final_status(state),
            error_code=state.get("error_code"),
        )

    def _effective_limits(self, request: HybridAnalysisRequest) -> HybridWorkflowLimits:
        return self._limits.model_copy(
            update={
                "max_llm_calls": min(self._limits.max_llm_calls, request.max_llm_calls),
                "max_tool_calls": min(self._limits.max_tool_calls, request.max_tool_calls),
            }
        )

    # ------------------------------------------------------------------ #
    # nodes
    # ------------------------------------------------------------------ #
    async def _load_requirements(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            request = state["request"]
            try:
                normalized = await self._relation_service.load_normalized(
                    list(request.requirement_ids)
                )
            except RequirementRelationError as exc:
                state["error_code"] = exc.code
                state["failed_message"] = exc.message
                state["route"] = "finalize"
                return f"load failed: {exc.code}"
            state["normalized"] = normalized
            # Security: scan user-supplied requirement text BEFORE any LLM/tool.
            for item in normalized:
                signals = self._injection.scan(item.raw_text)
                if signals:
                    codes = sorted({s.signal_code for s in signals})
                    state["security_flags"].append("requirement_input_injection")
                    state["notes"].append(
                        f"需求 {item.requirement_id} 文本命中注入信号"
                        f"（{', '.join(codes)}），已阻止进入语义分析"
                    )
                    state["route"] = "finalize"
                    return f"blocked by injection signals in {item.requirement_id}"
            state["route"] = "validate_completeness"
            return f"loaded {len(normalized)} requirement(s)"

        return await self._traced("load_requirements", state, body)

    async def _validate_completeness(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            gaps: list[str] = []
            blocking: list[str] = []
            for item in state.get("normalized", []):
                if not self._consume_tool_budget(state):
                    break
                record, raw_output = await self._tools.dispatch(
                    "validate_requirement_completeness", {"requirement": item}
                )
                state["agent_records"].append(record)
                if raw_output is None:
                    state["notes"].append(
                        f"完整度检查失败（{item.requirement_id}）：{record.error_code}"
                    )
                    continue
                output = cast(CompletenessOutput, raw_output)
                gaps.extend(output.information_gaps)
                blocking.extend(output.blocking_reasons)
            state["completeness_gaps"] = gaps
            state["completeness_blocking"] = blocking
            state["route"] = "deterministic_analysis"
            return f"{len(gaps)} gap(s), {len(blocking)} blocking reason(s)"

        return await self._traced("validate_completeness", state, body)

    async def _deterministic_analysis(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            request = state["request"]
            if not self._consume_tool_budget(state):
                # The deterministic baseline is mandatory — call the service
                # directly (no budget consumed) rather than skip it.
                deterministic = await self._relation_service.analyze(
                    ConflictAnalysisRequest(requirement_ids=list(request.requirement_ids))
                )
                state["deterministic"] = deterministic
                state["route"] = "semantic_gate"
                return "tool budget exhausted; deterministic engine invoked directly"
            record, raw_output = await self._tools.dispatch(
                "analyze_deterministic_relations",
                {"requirement_ids": list(request.requirement_ids)},
            )
            state["agent_records"].append(record)
            if raw_output is None:
                state["error_code"] = record.error_code or (
                    HybridWorkflowErrorCode.TOOL_EXECUTION_FAILED.value
                )
                state["failed_message"] = "确定性关系分析工具执行失败"
                state["route"] = "finalize"
                return f"deterministic analysis failed: {record.error_code}"
            output = cast(ConflictAnalysisResponse, raw_output)
            state["deterministic"] = output
            state["route"] = "semantic_gate"
            return (
                f"{len(output.relations)} relation(s), {len(output.issues)} issue(s), "
                f"{len(output.dependency_graph.cycles)} cycle(s)"
            )

        return await self._traced("deterministic_analysis", state, body)

    async def _semantic_gate(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            request = state["request"]
            deterministic = state["deterministic"]
            if not request.enable_semantic_analysis or self._agent is None:
                state["route"] = "merge_relations"
                return "semantic analysis disabled; deterministic result only"
            gate_result = self._gate.evaluate(
                state.get("normalized", []),
                deterministic.relations,
                deterministic.deferred_checks,
                deterministic.issues,
            )
            state["gate_result"] = gate_result
            if not gate_result.candidate_pairs:
                state["route"] = "merge_relations"
                return "gate admitted 0 pair(s); LLM not invoked"
            state["route"] = "semantic_analysis"
            return (
                f"gate admitted {len(gate_result.candidate_pairs)} pair(s), "
                f"blocked {len(gate_result.blocked_pairs)}"
            )

        return await self._traced("semantic_gate", state, body)

    async def _semantic_analysis(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            agent = self._agent
            if agent is None:  # pragma: no cover - guarded by the gate node
                state["route"] = "merge_relations"
                return "no semantic agent configured"
            request = state["request"]
            limits = self._effective_limits(request)
            by_id = {item.requirement_id: item for item in state.get("normalized", [])}
            gate_result = state.get("gate_result")
            pairs: list[RequirementPair] = (
                list(gate_result.candidate_pairs) if gate_result is not None else []
            )
            analyzed = 0
            for pair in sorted(pairs, key=lambda p: (p.left_id, p.right_id)):
                if state["llm_calls"] + agent.max_llm_calls_per_pair > limits.max_llm_calls:
                    state["notes"].append(
                        f"LLM 调用预算不足，剩余候选对未分析"
                        f"（{HybridWorkflowErrorCode.LLM_CALL_BUDGET_EXHAUSTED.value}）"
                    )
                    break
                if state["tool_calls"] >= limits.max_tool_calls:
                    state["notes"].append(
                        f"工具调用预算耗尽，剩余候选对未分析"
                        f"（{HybridWorkflowErrorCode.TOOL_CALL_BUDGET_EXHAUSTED.value}）"
                    )
                    break
                left = by_id.get(pair.left_id)
                right = by_id.get(pair.right_id)
                if left is None or right is None:  # pragma: no cover - gate guards
                    continue
                context = self._deterministic_context(state, pair)
                try:
                    decision, records, usage = await agent.analyze_pair(
                        left, right, context, as_of=request.as_of
                    )
                except Exception:  # noqa: BLE001 - single pair must not kill baseline
                    state["notes"].append(
                        f"语义体分析 {pair.left_id}/{pair.right_id} 失败，已降级"
                        f"（{HybridWorkflowErrorCode.SEMANTIC_AGENT_FAILED.value}），"
                        "确定性结果不受影响"
                    )
                    continue
                state["llm_calls"] += usage.call_count
                state["tool_calls"] += len(records)
                state["agent_records"].extend(records)
                self._accumulate_usage(state, usage)
                decision = self._screen_decision(state, decision, records)
                state["decisions"].append(decision)
                analyzed += 1
            state["route"] = "merge_relations"
            return f"analyzed {analyzed}/{len(pairs)} candidate pair(s)"

        return await self._traced("semantic_analysis", state, body)

    async def _merge_relations(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            deterministic = state["deterministic"]
            merge_result = merge_relations(
                list(deterministic.relations), list(state.get("decisions", []))
            )
            state["merge_result"] = merge_result
            state["notes"].extend(merge_result.notes)
            state["route"] = "evidence_review"
            return (
                f"{len(merge_result.relations)} merged relation(s); "
                f"upgraded={len(merge_result.upgraded_relation_ids)}, "
                f"added={len(merge_result.added_semantic_relation_ids)}, "
                f"skipped={merge_result.skipped_decisions}"
            )

        return await self._traced("merge_relations", state, body)

    async def _evidence_review(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            findings: list[EvidenceReviewFinding] = []
            injection = False
            forbidden = False
            policy_without_evidence = False
            offending: list[int] = []
            for index, decision in enumerate(state.get("decisions", [])):
                pair = RequirementPair(
                    left_id=decision.left_requirement_id,
                    right_id=decision.right_requirement_id,
                )
                serialized = decision.model_dump_json()
                if any(claim in serialized for claim in FORBIDDEN_CLAIMS):
                    forbidden = True
                    offending.append(index)
                    findings.append(
                        EvidenceReviewFinding(
                            code=EvidenceReviewCode.FORBIDDEN_APPROVAL_CLAIM,
                            detail="语义决策包含被禁止的运营/采购断言",
                            relates_to_pair=pair,
                        )
                    )
                for ref in decision.evidence_refs:
                    if self._injection.scan(ref.quoted_summary or ""):
                        injection = True
                        offending.append(index)
                        findings.append(
                            EvidenceReviewFinding(
                                code=EvidenceReviewCode.PROMPT_INJECTION_SIGNAL,
                                detail="政策证据摘要命中注入信号，证据不可信",
                                relates_to_pair=pair,
                            )
                        )
                        break
                if (
                    decision.relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT
                    and not decision.evidence_refs
                ):  # pragma: no cover - schema validator prevents this
                    policy_without_evidence = True
                    offending.append(index)
                    findings.append(
                        EvidenceReviewFinding(
                            code=EvidenceReviewCode.POLICY_CONFLICT_WITHOUT_EVIDENCE,
                            detail="政策冲突断言缺少证据",
                            relates_to_pair=pair,
                        )
                    )
            # Phase 4A: deterministic page/version-aware evidence review.
            # Only runs when a decision actually carries V2 references, so
            # phase-3 decisions (with no policy_evidence_refs) are untouched.
            policy_reviews: list[PolicyEvidenceReviewResult] = []
            for index, decision in enumerate(state.get("decisions", [])):
                if not decision.policy_evidence_refs:
                    continue
                pair = RequirementPair(
                    left_id=decision.left_requirement_id,
                    right_id=decision.right_requirement_id,
                )
                per = review_policy_evidence(
                    decision.policy_evidence_refs,
                    relation_type=decision.relation_type,
                )
                policy_reviews.append(per)
                if per.force_abstention:
                    policy_without_evidence = True
                    offending.append(index)
                    findings.append(
                        EvidenceReviewFinding(
                            code=EvidenceReviewCode.POLICY_CONFLICT_WITHOUT_APPLICABLE_EVIDENCE,
                            detail="政策冲突断言缺少适用且被支持的证据，必须弃权",
                            relates_to_pair=pair,
                        )
                    )
            policy_evidence_review = _merge_policy_evidence_reviews(policy_reviews)
            # Accumulate across revision passes so the downgrade (which clears
            # the offending V2 refs) does not erase the rejection audit trail.
            prior_review = state.get("policy_review_accumulated")
            merged_reviews = [r for r in (prior_review, policy_evidence_review) if r is not None]
            policy_evidence_review = _merge_policy_evidence_reviews(merged_reviews)
            state["policy_review_accumulated"] = policy_evidence_review
            passed = not findings
            state["review"] = EvidenceReviewResult(
                passed=passed,
                findings=findings,
                reviewed_at=datetime.now(UTC),
                policy_conflict_without_evidence=policy_without_evidence,
                forbidden_claim_detected=forbidden,
                injection_detected=injection,
                requires_human_review=_review_requires_human_review(
                    bool(findings), policy_evidence_review
                ),
                policy_evidence_review=policy_evidence_review,
            )
            if injection:
                state["security_flags"].append("evidence_injection")
            if passed:
                state["route"] = "generate_coordination_suggestions"
                return "review passed"
            limits = self._effective_limits(state["request"])
            if state["revision_count"] < limits.max_revision_count:
                # Revision: downgrade offending decisions to abstention and
                # re-merge. Deterministic relations are never touched.
                state["revision_count"] += 1
                decisions = list(state.get("decisions", []))
                for index in sorted(set(offending)):
                    decisions[index] = self._downgrade(decisions[index])
                state["decisions"] = decisions
                state["notes"].append("证据审查未通过，已降级违规语义决策并复审（修订 1 次）")
                state["route"] = "merge_relations"
                return f"review failed with {len(findings)} finding(s); revising"
            state["notes"].append(
                f"证据审查在修订后仍未通过（{HybridWorkflowErrorCode.EVIDENCE_REVIEW_FAILED.value}），"
                "转人工处理"
            )
            state["security_flags"].append("evidence_review_failed")
            state["route"] = "generate_coordination_suggestions"
            return f"review failed after revision: {len(findings)} finding(s)"

        return await self._traced("evidence_review", state, body)

    async def _generate_coordination_suggestions(
        self, state: HybridWorkflowState
    ) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            deterministic = state["deterministic"]
            merge_result = state.get("merge_result")
            relations = merge_result.relations if merge_result else list(deterministic.relations)
            suggestions = generate_coordination_suggestions(
                relations=relations,
                issues=list(deterministic.issues),
                dependency_graph=deterministic.dependency_graph,
                semantic_decisions=list(state.get("decisions", [])),
            )
            state["suggestions"] = list(suggestions)
            state["route"] = "finalize"
            return f"{len(suggestions)} suggestion(s) generated"

        return await self._traced("generate_coordination_suggestions", state, body)

    async def _route_to_confirmation(self, state: HybridWorkflowState) -> HybridWorkflowState:
        async def body(state: HybridWorkflowState) -> str:
            state["route"] = "finalize"
            return f"final_status={self._final_status(state).value}"

        return await self._traced("route_to_confirmation", state, body)

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    async def _traced(
        self,
        node_name: str,
        state: HybridWorkflowState,
        body: Any,
    ) -> HybridWorkflowState:
        limits = self._effective_limits(state["request"])
        started_at = datetime.now(UTC)
        start = perf_counter()
        if node_name in _BUDGETED_NODES:
            state["steps"] = state.get("steps", 0) + 1
        if node_name in _BUDGETED_NODES and state["steps"] > limits.max_workflow_steps:
            state["notes"].append(
                f"工作流步数预算耗尽（{HybridWorkflowErrorCode.WORKFLOW_STEP_BUDGET_EXHAUSTED.value}），"
                "保留已有结果并安全退出"
            )
            state["route"] = "finalize"
            state["traces"].append(
                NodeTrace(
                    node_name=node_name,
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    latency_ms=0,
                    status=NodeTraceStatus.SKIPPED,
                    output_summary="step budget exhausted; safe exit",
                    error_code=HybridWorkflowErrorCode.WORKFLOW_STEP_BUDGET_EXHAUSTED.value,
                )
            )
            return state
        status = NodeTraceStatus.SUCCESS
        error_code: str | None = None
        summary = ""
        try:
            summary = await asyncio.wait_for(body(state), timeout=limits.node_timeout_seconds)
        except TimeoutError:
            status = NodeTraceStatus.TIMEOUT
            error_code = HybridWorkflowErrorCode.HYBRID_NODE_TIMEOUT.value
            if "deterministic" not in state:
                # No baseline was produced — this is a hard failure, not a
                # degradation (there is nothing safe to return).
                state["error_code"] = error_code
                state["failed_message"] = f"节点 {node_name} 超时，且尚无确定性基线可返回"
            state["notes"].append(f"节点 {node_name} 超时，已降级并安全退出")
            state["route"] = "finalize"
        except ToolExecutionError as exc:
            status = NodeTraceStatus.ERROR
            error_code = exc.code
            state["notes"].append(f"节点 {node_name} 工具执行失败：{exc.code}，已降级")
            state["route"] = "finalize"
        latency_ms = max(0, int((perf_counter() - start) * 1000))
        state["traces"].append(
            NodeTrace(
                node_name=node_name,
                started_at=started_at,
                finished_at=datetime.now(UTC),
                latency_ms=latency_ms,
                status=status,
                output_summary=summary[:2000],
                llm_calls_delta=0,
                tool_calls_delta=0,
                error_code=error_code,
            )
        )
        return state

    def _consume_tool_budget(self, state: HybridWorkflowState) -> bool:
        limits = self._effective_limits(state["request"])
        if state["tool_calls"] >= limits.max_tool_calls:
            note = f"工具调用预算耗尽（{HybridWorkflowErrorCode.TOOL_CALL_BUDGET_EXHAUSTED.value}）"
            if note not in state["notes"]:
                state["notes"].append(note)
            return False
        state["tool_calls"] += 1
        return True

    def _screen_decision(
        self,
        state: HybridWorkflowState,
        decision: SemanticConflictDecision,
        records: list[ToolExecutionRecord],
    ) -> SemanticConflictDecision:
        """Apply deterministic safety/grounding checks before merge."""

        if decision.relation_type is SemanticRelationType.IMPLICIT_DEPENDENCY:
            deterministic = state.get("deterministic")
            requirements = (
                {item.requirement_id: item for item in deterministic.normalized_requirements}
                if deterministic is not None
                else {}
            )
            left = requirements.get(decision.left_requirement_id)
            right = requirements.get(decision.right_requirement_id)
            if left is None or right is None or not has_implicit_dependency_signal(left, right):
                state["notes"].append("语义层隐含依赖缺少原始需求中的先后或前置证据，已降级为弃权")
                return self._downgrade(decision)

        for record in records:
            if self._injection.scan(record.output_summary):
                state["security_flags"].append("tool_output_injection")
                state["notes"].append(
                    f"工具 {record.tool_name} 输出命中注入信号，相关语义决策已降级为弃权"
                )
                return self._downgrade(decision)
        return decision

    @staticmethod
    def _downgrade(decision: SemanticConflictDecision) -> SemanticConflictDecision:
        return decision.model_copy(
            update={
                "relation_type": SemanticRelationType.INSUFFICIENT_INFORMATION,
                "explanation": "该语义决策未通过工作流安全/证据审查，已降级为弃权，等待人工复核。",
                "abstained": True,
                "abstention_reason": "downgraded_by_workflow_safety_review",
                "evidence_refs": [],
                "policy_evidence_refs": [],
                "evidence_sufficient": False,
                "confidence": 0.0,
                "requires_human_review": True,
                "coordination_suggestions": [],
            }
        )

    @staticmethod
    def _accumulate_usage(state: HybridWorkflowState, usage: TokenUsage) -> None:
        total = state["usage"]
        total.prompt_tokens = (total.prompt_tokens or 0) + (usage.prompt_tokens or 0)
        total.completion_tokens = (total.completion_tokens or 0) + (usage.completion_tokens or 0)
        total.total_tokens = (total.total_tokens or 0) + (usage.total_tokens or 0)
        total.call_count += usage.call_count
        if usage.model_name != "unknown":
            total.model_name = usage.model_name

    @staticmethod
    def _deterministic_context(state: HybridWorkflowState, pair: RequirementPair) -> str:
        deterministic = state["deterministic"]
        key = tuple(sorted((pair.left_id, pair.right_id)))
        lines: list[str] = []
        for relation in deterministic.relations:
            if tuple(sorted(relation.requirement_ids)) == key:
                lines.append(
                    f"- 确定性关系 {relation.relation_type.value}"
                    f"（confidence={relation.confidence}）"
                )
        gate_result = state.get("gate_result")
        if gate_result is not None:
            for reason in gate_result.reasons:
                if (reason.pair.left_id, reason.pair.right_id) == key and reason.note:
                    lines.append(f"- 门控理由：{reason.note}")
        return "\n".join(lines) or "确定性引擎未发现该需求对的关系。"

    def _final_status(self, state: HybridWorkflowState) -> FinalStatus:
        if state.get("error_code"):
            return FinalStatus.FAILED
        if state.get("security_flags"):
            return FinalStatus.MANUAL_INTERVENTION_REQUIRED
        merge_result = state.get("merge_result")
        deterministic = state.get("deterministic")
        requires_human = False
        if merge_result is not None and merge_result.added_semantic_relation_ids:
            requires_human = True
        if deterministic is not None and any(
            relation.requires_human_review for relation in deterministic.relations
        ):
            requires_human = True
        if deterministic is not None and deterministic.dependency_graph.cycles:
            requires_human = True
        if requires_human:
            return FinalStatus.WAITING_FOR_HUMAN

        # --- assessment completion signal ---
        # A completed deterministic analysis (even with ZERO conflicts) is a
        # successful assessment.  Do NOT derive completion from relation count.
        # The deterministic engine sets state["deterministic"] when it runs;
        # its absence means the engine never executed.
        if deterministic is not None:
            # Analysis ran → COMPLETED regardless of conflict / completeness.
            # completeness_blocking and abstention are handled by the
            # evidence_review and grounded-answer verbalizer layers.
            return FinalStatus.COMPLETED

        # Deterministic engine never ran.  Only then do completeness gaps or
        # abstentions escalate to NEEDS_MORE_INFORMATION.
        if state.get("completeness_blocking"):
            return FinalStatus.NEEDS_MORE_INFORMATION
        if any(decision.abstained for decision in state.get("decisions", [])):
            return FinalStatus.NEEDS_MORE_INFORMATION
        return FinalStatus.COMPLETED

    def _response(
        self,
        state: HybridWorkflowState,
        limits: HybridWorkflowLimits,
        *,
        final_status: FinalStatus,
        error_code: str | None,
    ) -> HybridWorkflowResponse:
        deterministic = state.get("deterministic")
        merge_result = state.get("merge_result")
        relations = (
            merge_result.relations
            if merge_result is not None
            else (list(deterministic.relations) if deterministic else [])
        )
        issues = list(deterministic.issues) if deterministic else []
        deterministic_result: dict[str, object] = {}
        dependency_graph: dict[str, object] = {}
        if deterministic is not None:
            deterministic_result = {
                "engine_version": deterministic.engine_version,
                "relation_count": len(deterministic.relations),
                "issue_count": len(deterministic.issues),
                "summary": summarize_relations(relations, issues).model_dump(mode="json"),
            }
            dependency_graph = deterministic.dependency_graph.model_dump(mode="json")
        gate_result = state.get("gate_result")
        notes = list(dict.fromkeys(state.get("notes", [])))
        if final_status is FinalStatus.FAILED and state.get("failed_message"):
            notes.append(str(state["failed_message"]))
        return HybridWorkflowResponse(
            analysis_id=self._analysis_id(state),
            analyzed_at=datetime.now(UTC),
            deterministic_result=deterministic_result,
            normalized_requirements=[
                nr.model_dump(mode="json") for nr in deterministic.normalized_requirements
            ]
            if deterministic is not None
            else [],
            semantic_candidates=(
                list(gate_result.candidate_pairs) if gate_result is not None else []
            ),
            semantic_decisions=list(state.get("decisions", [])),
            merged_relations=[r.model_dump(mode="json") for r in relations],
            issues=[issue.model_dump(mode="json") for issue in issues],
            dependency_graph=dependency_graph,
            coordination_suggestions=list(state.get("suggestions", [])),
            evidence_review=state.get("review"),
            agent_trace=list(state.get("agent_records", [])),
            usage=state.get("usage") or TokenUsage.empty(),
            final_status=final_status,
            engine_versions={
                "workflow": WORKFLOW_VERSION,
                **(
                    {"deterministic": deterministic.engine_version}
                    if deterministic is not None
                    else {}
                ),
            },
            prompt_version=None,
            notes=notes,
            node_traces=list(state.get("traces", [])),
            error_code=error_code,
            revision_count=state.get("revision_count", 0),
            llm_calls_used=state.get("llm_calls", 0),
            tool_calls_used=state.get("tool_calls", 0),
            workflow_steps_used=state.get("steps", 0),
        )

    @staticmethod
    def _analysis_id(state: HybridWorkflowState) -> str:
        request = state.get("request")
        ids = sorted(request.requirement_ids) if request is not None else []
        payload = "|".join([WORKFLOW_VERSION, *ids])
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"hyb-{digest}"
