from __future__ import annotations

import logging
import sys
import traceback
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.agents.conversation_planner import ConversationDecision, ConversationPlanner
from app.agents.fact_extractor import (
    CapacityExceededError,
    ExtractionFailedError,
    FactExtractionModel,
)
from app.agents.requirement_resolver import RequirementResolver
from app.constants import MAX_REQUIREMENTS
from app.domain.input_segmentation import DeterministicInputSegmenter, InputSegmenter
from app.exceptions import ApiError
from app.schemas.agent_chat import (
    AgentChatTurnRequest,
    AgentChatTurnResponse,
    AgentCitation,
    AgentEvent,
)
from app.schemas.atomic_fact import FactType, TrackedFact, TrackedFactStatus
from app.schemas.conversation_state import ConversationState, PersistedPolicyEvidence
from app.schemas.pipeline import (
    CapacityInfo,
    RequirementPipelineRequest,
    RequirementPipelineResponse,
)
from app.schemas.web_search import WebSearchArgs, WebSearchOutput
from app.security.content import ContentSecurityGateway
from app.services.answer_context_builder import AnswerContextBuilder
from app.services.grounded_answer_verbalizer import (
    GroundedAnswerVerbalizer,
    VerbalizerError,
)
from app.services.operational_consistency import render_history_summary, render_policy_answer
from app.services.response_generation import AnalysisResponseGenerator
from app.tools.policy_evidence_tool import (
    PolicyEvidenceOutput,
    SearchPolicyEvidenceArgs,
    SearchPolicyEvidenceTool,
)

logger = logging.getLogger(__name__)

# Stage names for structured debug tracing.
_STAGE = (
    "TURN_START",
    "STATE_LOAD_START",
    "STATE_LOAD_OK",
    "REQUEST_HYDRATE_START",
    "REQUEST_HYDRATE_OK",
    "PLANNER_START",
    "PLANNER_OK",
    "PIPELINE_REQUEST_BUILD_START",
    "PIPELINE_REQUEST_BUILD_OK",
    "PIPELINE_START",
    "PIPELINE_OK",
    "RESPONSE_GENERATION_START",
    "RESPONSE_GENERATION_OK",
    "STATE_SAVE_START",
    "STATE_SAVE_OK",
    "TURN_COMPLETE",
)


class PipelineProtocol(Protocol):
    async def run(self, request: RequirementPipelineRequest) -> RequirementPipelineResponse: ...


class PolicySearchProtocol(Protocol):
    async def search(self, args: SearchPolicyEvidenceArgs) -> PolicyEvidenceOutput: ...


class WebSearchProtocol(Protocol):
    async def search(self, args: WebSearchArgs) -> WebSearchOutput: ...


class PolicySearchAdapter:
    def __init__(self, tool: SearchPolicyEvidenceTool) -> None:
        self._tool = tool

    async def search(self, args: SearchPolicyEvidenceArgs) -> PolicyEvidenceOutput:
        return await self._tool.execute(args)


class ConversationAgentError(ApiError):
    pass


class ConversationStateStoreProto(Protocol):
    """Protocol for the state store so tests can supply a stub."""

    async def load(self, conversation_id: str) -> ConversationState | None: ...

    async def save_from_turn(
        self,
        conversation_id: str,
        turn_index: int,
        message: str,
        response: AgentChatTurnResponse,
        *,
        tracked_facts: list[TrackedFact] | None = None,
        adopted_policy_evidence: list[PersistedPolicyEvidence] | None = None,
    ) -> ConversationState: ...


AgentEventSink = Callable[[AgentEvent], Awaitable[None]]


class ConversationAgentService:
    """Bounded conversational controller over existing analysis and retrieval tools."""

    def __init__(
        self,
        *,
        planner: ConversationPlanner,
        pipeline_service: PipelineProtocol,
        policy_search: PolicySearchProtocol,
        web_search: WebSearchProtocol,
        allow_web_search: bool,
        enable_semantic_analysis: bool,
        security_gateway: ContentSecurityGateway | None = None,
        state_store: ConversationStateStoreProto | None = None,
        response_generator: AnalysisResponseGenerator | None = None,
        requirement_resolver: RequirementResolver | None = None,
        segmenter: InputSegmenter | None = None,
        fact_extractor: FactExtractionModel | None = None,
        # F2.8.1: optional LLM verbalizer for grounded natural language answers.
        answer_context_builder: AnswerContextBuilder | None = None,
        llm_verbalizer: GroundedAnswerVerbalizer | None = None,
    ) -> None:
        self._planner = planner
        self._pipeline = pipeline_service
        self._policy = policy_search
        self._web = web_search
        self._allow_web_search = allow_web_search
        self._enable_semantic_analysis = enable_semantic_analysis
        self._security = security_gateway or ContentSecurityGateway()
        self._state_store = state_store
        self._response_generator = response_generator or AnalysisResponseGenerator()
        # F2.9.3: reconstructs the complete requirement set from facts + state.
        self._requirement_resolver = requirement_resolver or RequirementResolver()
        # F2.9.3: deterministic input segmentation (structural boundaries only).
        self._segmenter = segmenter or DeterministicInputSegmenter()
        # F2.9.3: LLM-based atomic fact extraction (or fake for offline mode).
        self._fact_extractor: FactExtractionModel | None = fact_extractor
        # F2.8.1: grounded answer generation (optional — when absent falls back
        # to deterministic renderer).
        self._answer_context_builder = answer_context_builder
        self._llm_verbalizer = llm_verbalizer

    async def run_turn(
        self,
        request: AgentChatTurnRequest,
        *,
        event_sink: AgentEventSink | None = None,
    ) -> AgentChatTurnResponse:
        cid = request.conversation_id
        _log_stage("TURN_START", cid, turn_id=0, extra={"message": request.message})

        # --- Security precheck ---
        try:
            self._validate_current_message(request)
        except Exception:
            _log_stage_failure(
                "TURN_START",
                cid,
                turn_id=0,
                action="precheck",
                exception=_capture_exc(),
            )
            raise

        # --- Restore previous session state if the client didn't send it ---
        restored_state: ConversationState | None = None
        turn_index = 0

        _log_stage("STATE_LOAD_START", cid, turn_id=0)
        try:
            if request.conversation_state is None and self._state_store is not None:
                restored_state = await self._state_store.load(request.conversation_id)
                if restored_state is not None:
                    logger.info(
                        "[STAGE] STATE_LOAD_OK restored turn %d → turn %d for %r",
                        restored_state.turn_index,
                        restored_state.turn_index + 1,
                        cid,
                    )
                    _log_stage(
                        "REQUEST_HYDRATE_START",
                        cid,
                        turn_id=restored_state.turn_index + 1,
                    )
                    request = self._hydrate_request(request, restored_state)
                    turn_index = restored_state.turn_index + 1
                    _log_stage("REQUEST_HYDRATE_OK", cid, turn_id=turn_index)
                else:
                    _log_stage(
                        "STATE_LOAD_OK", cid, turn_id=0, extra={"detail": "no previous state found"}
                    )
            elif request.conversation_state is not None:
                turn_index = request.conversation_state.turn_index + 1
                _log_stage(
                    "STATE_LOAD_OK",
                    cid,
                    turn_id=turn_index,
                    extra={"detail": "client-supplied state"},
                )
            else:
                _log_stage(
                    "STATE_LOAD_OK", cid, turn_id=0, extra={"detail": "no state store configured"}
                )
        except Exception:
            _log_stage_failure(
                "STATE_LOAD_START",
                cid,
                turn_id=0,
                action="state_load",
                exception=_capture_exc(),
            )
            raise

        # --- Planner ---
        _log_stage(
            "PLANNER_START",
            cid,
            turn_id=turn_index,
            extra={"has_analysis_summary": request.analysis_summary is not None},
        )
        try:
            await _publish_event(
                event_sink,
                AgentEvent(kind="planning", label="正在理解任务", status="running"),
            )
            decision = await self._planner.decide(request)
        except Exception:
            _log_stage_failure(
                "PLANNER_START",
                cid,
                turn_id=turn_index,
                action="planner.decide",
                exception=_capture_exc(),
            )
            raise

        _log_stage("PLANNER_OK", cid, turn_id=turn_index, extra={"action": decision.action})

        events = [
            AgentEvent(
                kind="planning",
                label="判断任务意图",
                detail=decision.execution_summary,
                status="completed",
            )
        ]
        await _publish_event(event_sink, events[-1])

        if decision.action in {"analyze", "reanalyze"}:
            # --- F2.9.3: Input Segmentation ---
            segments = self._segmenter.segment(request.message)
            _log_stage(
                "PIPELINE_REQUEST_BUILD_START",
                cid,
                turn_id=turn_index,
                extra={"action": decision.action, "segment_count": len(segments)},
            )

            # --- F2.9.3: Fact Extraction (if extractor is wired) ---
            coverage_report = None
            capacity_info: CapacityInfo | None = None
            # F2.9.3c: carried to _maybe_save_state for persistence.
            resolved_tracked_facts: list[TrackedFact] | None = None
            # F2.9.3d §八 fail-fast: set when every business update in this
            # turn came back unresolved. Checked before the pipeline builds.
            all_ops_unresolved = False
            unresolved_ops_this_turn: list[dict[str, object]] = []
            turn_type = "initial" if decision.action == "analyze" else "update"
            state_summary = (
                request.conversation_state.to_analysis_summary_text()
                if request.conversation_state
                else None
            )

            try:
                if self._fact_extractor is not None:
                    # Full fact-based pipeline
                    facts = await self._fact_extractor.extract(
                        segments=segments,
                        existing_state_summary=state_summary,
                        turn_type=turn_type,
                        message=request.message,
                    )

                    # Fact-based resolution with coverage audit
                    resolution = self._requirement_resolver.resolve_from_facts(
                        facts=facts,
                        segments=segments,
                        state=request.conversation_state,
                        message=request.message,
                        turn_type=turn_type,
                    )
                    requirements = resolution.requirements
                    coverage_report = resolution.coverage
                    resolved_tracked_facts = resolution.tracked_facts
                    all_ops_unresolved = resolution.all_operations_unresolved
                    unresolved_ops_this_turn = resolution.unresolved_operations

                    # Log coverage issues
                    if not resolution.coverage.is_complete:
                        logger.warning(
                            "Segment coverage incomplete: %.0f%% (%d/%d unaccounted). "
                            "Unaccounted segments: %s",
                            resolution.coverage.segment_coverage * 100,
                            resolution.coverage.unaccounted_count,
                            resolution.coverage.total_segments,
                            [
                                s.segment_text_preview[:80]
                                for s in resolution.coverage.unaccounted_segments
                            ],
                        )
                else:
                    # Legacy fallback (no fact extractor wired)
                    requirements = self._requirement_resolver.resolve(
                        action=decision.action,
                        message=request.message,
                        state=request.conversation_state,
                        hint=None,
                    )
            except ExtractionFailedError as exc:
                logger.error(
                    "Fact extraction failed after %d attempts: %s",
                    exc.attempts,
                    exc.failure_reason,
                )
                response = AgentChatTurnResponse(
                    conversation_id=request.conversation_id,
                    action="clarify",
                    answer=(
                        "需求理解暂未成功，请尝试用更明确的方式重新描述需求。"
                        "建议：\n"
                        "1. 使用编号列表逐条列出需求\n"
                        "2. 明确标出各任务所属部门\n"
                        "3. 避免过长、过复杂的自然语言描述"
                    ),
                    events=events,
                )
                await self._maybe_save_state(request, response, restored_state, turn_index)
                return response
            except CapacityExceededError as exc:
                logger.warning(
                    "Capacity exceeded: %d identified, max %d",
                    exc.identified_count,
                    exc.max_supported,
                )
                response = AgentChatTurnResponse(
                    conversation_id=request.conversation_id,
                    action="clarify",
                    answer=(
                        f"已识别 {exc.identified_count} 条需求，"
                        f"当前单次最大支持 {exc.max_supported} 条。"
                        f"{exc.suggestion}。"
                    ),
                    events=events,
                )
                await self._maybe_save_state(request, response, restored_state, turn_index)
                return response

            _log_stage(
                "PIPELINE_REQUEST_BUILD_START",
                cid,
                turn_id=turn_index,
                extra={
                    "action": decision.action,
                    "requirement_count": len(requirements),
                    "requirements": requirements,
                },
            )

            # F2.9.3d §八 fail-fast: every business update in this turn came
            # back unresolved. This is NOT a successful analysis — surface an
            # explicit clarification instead of feeding the pipeline a state
            # that silently ignored the user's input. Must be checked BEFORE
            # the empty-requirements invariant below: in the all-unresolved
            # case with no prior state, requirements is legitimately empty.
            if all_ops_unresolved:
                _log_stage(
                    "PIPELINE_REQUEST_BUILD_OK",
                    cid,
                    turn_id=turn_index,
                    extra={
                        "action": decision.action,
                        "all_operations_unresolved": len(unresolved_ops_this_turn),
                    },
                )
                response = AgentChatTurnResponse(
                    conversation_id=request.conversation_id,
                    action="clarify",
                    answer=self._unresolved_clarify_answer(unresolved_ops_this_turn),
                    events=events,
                )
                await self._maybe_save_state(
                    request,
                    response,
                    restored_state,
                    turn_index,
                    tracked_facts=resolved_tracked_facts,
                )
                _log_stage(
                    "TURN_COMPLETE",
                    cid,
                    turn_id=turn_index,
                    extra={"action": "clarify", "reason": "all_operations_unresolved"},
                )
                return response

            # F2.9.3c fail-fast invariant: empty requirements after resolution
            # is always a data-plumbing bug — never a legitimate user scenario.
            # We catch it here with a clear internal error rather than letting
            # Pydantic's "List should have at least 1 item" leak to the UI.
            if not requirements:
                raise ConversationAgentError(
                    status_code=500,
                    code="EMPTY_RESOLVED_REQUIREMENTS",
                    message=(
                        "Requirement resolution produced zero requirements "
                        f"for action={decision.action} turn={turn_index}. "
                        "This is an internal data-flow error — the resolver "
                        "should always produce at least one requirement for "
                        "analyze/reanalyze."
                    ),
                )

            # Capacity check for legacy path
            if len(requirements) > MAX_REQUIREMENTS:
                capacity_info = CapacityInfo(
                    identified_count=len(requirements),
                    max_supported=MAX_REQUIREMENTS,
                    is_at_capacity=True,
                    suggestion="请缩小输入范围或分批提交",
                )

            try:
                pipeline_req = RequirementPipelineRequest(
                    requirements=requirements[:MAX_REQUIREMENTS],
                    enable_semantic_analysis=self._enable_semantic_analysis,
                    enable_policy_evidence=True,
                    require_human_confirmation=True,
                    data_classification=request.data_classification,
                )
            except Exception:
                _log_stage_failure(
                    "PIPELINE_REQUEST_BUILD_START",
                    cid,
                    turn_id=turn_index,
                    action=decision.action,
                    exception=_capture_exc(),
                )
                raise

            _log_stage(
                "PIPELINE_REQUEST_BUILD_OK",
                cid,
                turn_id=turn_index,
                extra={"validated_requirements": pipeline_req.requirements},
            )

            # --- Pipeline execution ---
            _log_stage(
                "PIPELINE_START",
                cid,
                turn_id=turn_index,
                extra={
                    "action": decision.action,
                    "requirement_count": len(pipeline_req.requirements),
                },
            )
            try:
                await _publish_event(
                    event_sink,
                    AgentEvent(
                        kind="tool",
                        label="运行需求工程工作流",
                        detail="结构化抽取、确定性分析、政策证据与人工门禁",
                        status="running",
                        tool_name="run_requirement_pipeline",
                    ),
                )
                pipeline = await self._pipeline.run(pipeline_req)
            except Exception:
                _log_stage_failure(
                    "PIPELINE_START",
                    cid,
                    turn_id=turn_index,
                    action=decision.action,
                    exception=_capture_exc(),
                )
                raise

            # Attach F2.9.3 metadata
            if coverage_report is not None:
                pipeline.coverage_report = coverage_report
            if capacity_info is not None:
                pipeline.capacity_info = capacity_info

            analysis = pipeline.analysis
            _backfill_analysis_from_tracked_facts(analysis, resolved_tracked_facts)
            _log_stage(
                "PIPELINE_OK",
                cid,
                turn_id=turn_index,
                extra={
                    "action": decision.action,
                    "final_status": analysis.final_status.value,
                    "requirement_count": analysis.requirement_count,
                    "relation_count": len(analysis.merged_relations),
                    "issue_count": len(analysis.issues),
                    "tool_call_count": analysis.usage.tool_calls_used,
                },
            )

            # --- Response generation ---
            _log_stage(
                "RESPONSE_GENERATION_START",
                cid,
                turn_id=turn_index,
                extra={"action": decision.action},
            )

            # Build events (always the same regardless of verbalizer path).
            workflow_event = AgentEvent(
                kind="tool",
                label="运行需求工程工作流",
                detail="结构化抽取、确定性分析、政策证据与人工门禁",
                status="completed",
                tool_name="run_requirement_pipeline",
            )
            analysis_event = AgentEvent(
                kind="analysis",
                label="完成结构化分析",
                detail=(
                    f"状态 {analysis.final_status.value}；"
                    f"需求 {analysis.requirement_count} 条；"
                    f"工具调用 {analysis.usage.tool_calls_used} 次"
                ),
            )
            answer_event = AgentEvent(
                kind="answer",
                label="形成可继续追问的答复",
            )
            events.extend([workflow_event, analysis_event, answer_event])
            for event in (workflow_event, analysis_event, answer_event):
                await _publish_event(event_sink, event)

            # F2.8.1: Try grounded LLM verbalizer first; fall back to
            # deterministic renderer on any failure. The pipeline succeeded —
            # a verbalizer failure must NEVER escalate to AGENT_STREAM_FAILED.
            answer: str
            answer_source: str
            # Analysis wording is part of the recording contract: it must be a
            # direct deterministic projection of the same structured result
            # used by history and exports. Real DeepSeek still performs the
            # planner/fact-extraction work, but it is not allowed to paraphrase
            # dimension outcomes into contradictory operational conclusions.
            if decision.action in {"analyze", "reanalyze"}:
                answer = self._response_generator.generate(decision.action, pipeline)
                answer_source = "deterministic_consistency"
                _log_stage(
                    "RESPONSE_GENERATION_OK",
                    cid,
                    turn_id=turn_index,
                    extra={"answer_source": answer_source},
                )
            elif self._llm_verbalizer is not None and self._answer_context_builder is not None:
                try:
                    ctx = self._answer_context_builder.build(
                        message=request.message,
                        pipeline=pipeline,
                        state=request.conversation_state,
                        previous_answer=_previous_answer_from_state(request.conversation_state),
                    )
                    answer = await self._llm_verbalizer.generate(ctx)
                    answer_source = "llm_verbalizer"
                    _log_stage(
                        "RESPONSE_GENERATION_OK",
                        cid,
                        turn_id=turn_index,
                        extra={"answer_source": "llm_verbalizer"},
                    )
                except VerbalizerError as exc:
                    logger.warning(
                        "[STAGE] RESPONSE_GENERATION_OK (verbalizer failed, "
                        "falling back to deterministic) cid=%r turn=%d: %s",
                        cid,
                        turn_index,
                        str(exc),
                    )
                    answer = self._response_generator.generate(decision.action, pipeline)
                    answer_source = "deterministic_fallback"
                    _log_stage(
                        "RESPONSE_GENERATION_OK",
                        cid,
                        turn_id=turn_index,
                        extra={"answer_source": "deterministic_fallback"},
                    )
                except Exception:
                    logger.warning(
                        "[STAGE] RESPONSE_GENERATION_OK (verbalizer unexpected "
                        "error, falling back to deterministic) cid=%r turn=%d",
                        cid,
                        turn_index,
                        exc_info=True,
                    )
                    answer = self._response_generator.generate(decision.action, pipeline)
                    answer_source = "deterministic_fallback"
                    _log_stage(
                        "RESPONSE_GENERATION_OK",
                        cid,
                        turn_id=turn_index,
                        extra={"answer_source": "deterministic_fallback"},
                    )
            else:
                answer = self._response_generator.generate(decision.action, pipeline)
                answer_source = "deterministic"
                _log_stage(
                    "RESPONSE_GENERATION_OK",
                    cid,
                    turn_id=turn_index,
                    extra={"answer_source": answer_source},
                )

            response = AgentChatTurnResponse(
                conversation_id=request.conversation_id,
                action=decision.action,
                answer=answer,
                events=events,
                pipeline=pipeline,
            )

            # --- State save ---
            _log_stage("STATE_SAVE_START", cid, turn_id=turn_index)
            try:
                await self._maybe_save_state(
                    request,
                    response,
                    restored_state,
                    turn_index,
                    tracked_facts=resolved_tracked_facts,
                )
            except Exception:
                _log_stage_failure(
                    "STATE_SAVE_START",
                    cid,
                    turn_id=turn_index,
                    action=decision.action,
                    exception=_capture_exc(),
                )
                # Do NOT re-raise — the response is already built and valid.
                # The ERROR-level log (above + inside _maybe_save_state)
                # ensures this failure is never silently swallowed.
            else:
                _log_stage("STATE_SAVE_OK", cid, turn_id=turn_index)

            _log_stage("TURN_COMPLETE", cid, turn_id=turn_index, extra={"action": decision.action})
            return response

        if decision.action == "search_policy":
            # Resolve jurisdiction: planner decision → conversation state
            # location hints → default "national".
            jurisdiction_id = _resolve_jurisdiction(
                decision=decision,
                request=request,
            )
            logger.info(
                "POLICY_SEARCH: jurisdiction=%s query=%s",
                jurisdiction_id,
                (decision.query or request.message)[:120],
            )
            args = SearchPolicyEvidenceArgs(
                query=decision.query or request.message,
                jurisdiction_id=jurisdiction_id,
                scenario_type=decision.scenario_type or "general",
                top_k=5,
            )
            await _publish_event(
                event_sink,
                AgentEvent(
                    kind="tool",
                    label="检索政策知识库",
                    status="running",
                    tool_name="search_policy_evidence",
                ),
            )
            policy_result = await self._policy.search(args)
            citations = _policy_citations(policy_result)
            adopted_evidence = _persisted_policy_evidence(policy_result, citations)
            events.append(
                AgentEvent(
                    kind="tool",
                    label="检索政策知识库",
                    detail=f"检索完成，命中 {len(citations)} 条可引用资料。",
                    tool_name="search_policy_evidence",
                )
            )
            await _publish_event(event_sink, events[-1])
            await _publish_event(
                event_sink,
                AgentEvent(kind="answer", label="正在形成政策答复", status="running"),
            )
            # The search result itself is the only source of policy claims.
            # Rendering is deterministic so a model cannot invent unnamed
            # documents or rules that do not appear in retrieved evidence.
            if adopted_evidence:
                jurisdiction = decision.jurisdiction_id
                if not jurisdiction and restored_state is not None:
                    jurisdiction = restored_state.primary_jurisdiction
                answer = render_policy_answer(adopted_evidence, jurisdiction=jurisdiction)
            elif policy_result.status == "found":
                # Backward-compatible guard for legacy adapters that report
                # found without returning evidence objects. Production search
                # returns either real objects or status=none/insufficient.
                answer = await self._planner.compose_answer(
                    request,
                    decision,
                    _policy_context(policy_result, 0),
                )
            else:
                answer = render_policy_answer([])
            events.append(AgentEvent(kind="answer", label="结合政策证据形成答复"))
            await _publish_event(event_sink, events[-1])
            response = AgentChatTurnResponse(
                conversation_id=request.conversation_id,
                action=decision.action,
                answer=answer,
                events=events,
                citations=citations,
            )
            _log_stage("STATE_SAVE_START", cid, turn_id=turn_index)
            try:
                await self._maybe_save_state(
                    request,
                    response,
                    restored_state,
                    turn_index,
                    adopted_policy_evidence=adopted_evidence,
                )
            except Exception:
                _log_stage_failure(
                    "STATE_SAVE_START",
                    cid,
                    turn_id=turn_index,
                    action=decision.action,
                    exception=_capture_exc(),
                )
            else:
                _log_stage("STATE_SAVE_OK", cid, turn_id=turn_index)

            _log_stage("TURN_COMPLETE", cid, turn_id=turn_index, extra={"action": decision.action})
            return response

        if decision.action == "search_web":
            if not self._allow_web_search:
                events.append(
                    AgentEvent(
                        kind="tool",
                        label="联网搜索未执行",
                        detail="管理员尚未启用公开 .gov.cn 联网搜索。",
                        status="skipped",
                        tool_name="search_web",
                    )
                )
                response = AgentChatTurnResponse(
                    conversation_id=request.conversation_id,
                    action=decision.action,
                    answer=(
                        "联网搜索当前未启用。目前无法确定您所询问的政策依据，"
                        "我没有伪造最新结果；可以先基于已索引政策库"
                        "回答，或由管理员启用公开 .gov.cn 搜索后重试。"
                    ),
                    events=events,
                )
                _log_stage("STATE_SAVE_START", cid, turn_id=turn_index)
                try:
                    await self._maybe_save_state(request, response, restored_state, turn_index)
                except Exception:
                    _log_stage_failure(
                        "STATE_SAVE_START",
                        cid,
                        turn_id=turn_index,
                        action=decision.action,
                        exception=_capture_exc(),
                    )
                else:
                    _log_stage("STATE_SAVE_OK", cid, turn_id=turn_index)

                _log_stage(
                    "TURN_COMPLETE", cid, turn_id=turn_index, extra={"action": decision.action}
                )
                return response
            web_result = await self._web.search(
                WebSearchArgs(
                    query=decision.query or request.message,
                    jurisdiction_id=decision.jurisdiction_id,
                    top_k=5,
                )
            )
            citations = _web_citations(web_result)
            events.append(
                AgentEvent(
                    kind="tool",
                    label="搜索公开政府网站",
                    detail=f"联网搜索完成，命中 {len(citations)} 条已校验来源。",
                    tool_name="search_web",
                )
            )
            await _publish_event(event_sink, events[-1])
            await _publish_event(
                event_sink,
                AgentEvent(kind="answer", label="正在形成公开资料答复", status="running"),
            )
            answer = await self._planner.compose_answer(
                request,
                decision,
                _web_context(web_result, len(citations)),
            )
            events.append(AgentEvent(kind="answer", label="结合公开来源形成答复"))
            await _publish_event(event_sink, events[-1])
            response = AgentChatTurnResponse(
                conversation_id=request.conversation_id,
                action=decision.action,
                answer=answer,
                events=events,
                citations=citations,
            )
            _log_stage("STATE_SAVE_START", cid, turn_id=turn_index)
            try:
                await self._maybe_save_state(request, response, restored_state, turn_index)
            except Exception:
                _log_stage_failure(
                    "STATE_SAVE_START",
                    cid,
                    turn_id=turn_index,
                    action=decision.action,
                    exception=_capture_exc(),
                )
            else:
                _log_stage("STATE_SAVE_OK", cid, turn_id=turn_index)

            _log_stage("TURN_COMPLETE", cid, turn_id=turn_index, extra={"action": decision.action})
            return response

        events.append(AgentEvent(kind="answer", label="结合当前上下文形成答复"))
        await _publish_event(event_sink, events[-1])
        response = AgentChatTurnResponse(
            conversation_id=request.conversation_id,
            action=decision.action,
            answer=self._compose_agent_answer(request, decision),
            events=events,
        )
        _log_stage("STATE_SAVE_START", cid, turn_id=turn_index)
        try:
            await self._maybe_save_state(request, response, restored_state, turn_index)
        except Exception:
            _log_stage_failure(
                "STATE_SAVE_START",
                cid,
                turn_id=turn_index,
                action=decision.action,
                exception=_capture_exc(),
            )
        else:
            _log_stage("STATE_SAVE_OK", cid, turn_id=turn_index)

        _log_stage("TURN_COMPLETE", cid, turn_id=turn_index, extra={"action": decision.action})
        return response

    async def _maybe_save_state(
        self,
        request: AgentChatTurnRequest,
        response: AgentChatTurnResponse,
        restored_state: ConversationState | None,
        turn_index: int,
        *,
        tracked_facts: list[TrackedFact] | None = None,
        adopted_policy_evidence: list[PersistedPolicyEvidence] | None = None,
    ) -> None:
        """Persist the completed turn's state if a state store is configured.

        State-save failures are logged at ERROR level (never silently swallowed)
        but do NOT block the already-generated response — the client still
        receives a valid turn result.

        F2.9.3c: ``tracked_facts`` flows from the resolver directly to the
        state store (not via the public pipeline response).  ``None`` means
        "this turn did not run the resolver" (answer / clarify / search_policy /
        search_web).
        """
        if self._state_store is None:
            logger.info(
                "[STAGE] STATE_SAVE_OK (skipped — no store) cid=%r",
                request.conversation_id,
            )
            return
        save_kwargs: dict[str, object] = {"tracked_facts": tracked_facts}
        if adopted_policy_evidence is not None:
            save_kwargs["adopted_policy_evidence"] = adopted_policy_evidence
        await self._state_store.save_from_turn(
            conversation_id=request.conversation_id,
            turn_index=turn_index,
            message=request.message,
            response=response,
            **save_kwargs,  # type: ignore[arg-type]
        )

    @staticmethod
    def _compose_agent_answer(
        request: AgentChatTurnRequest,
        decision: ConversationDecision,
    ) -> str:
        """Dedicated responder for ``answer`` / ``clarify`` turns (F2.9).

        The planner's ``answer`` is only a suggestion; when it is missing the
        agent answers from the restored conversation state (pending questions,
        then the analysis summary) instead of raising — the old behavior was a
        ValidationError surfacing as HTTP 502.
        """
        state = request.conversation_state
        history_tokens = ("原始冲突", "协调修改", "两次协调", "修改记录")
        if (
            state is not None
            and state.analysis_snapshots
            and any(token in request.message for token in history_tokens)
        ):
            return render_history_summary(state)

        policy_status_tokens = ("政策证据", "支持状态", "政策依据")
        if (
            state is not None
            and state.adopted_policy_evidence
            and any(token in request.message for token in policy_status_tokens)
        ):
            return render_policy_answer(
                state.adopted_policy_evidence,
                jurisdiction=state.primary_jurisdiction,
            )

        if decision.answer:
            # When the state has structured requirements, prepend them to the
            # planner's answer so the user sees actual recorded parameters —
            # the planner only sees a summary and may produce "待补充" text.
            if state is not None and state.requirements:
                req_lines = ["当前已记录的任务需求："]
                for i, req in enumerate(state.requirements):
                    idx = i + 1
                    req_lines.append(f"{idx}. {req.original_text}")
                return "\n".join(req_lines) + "\n\n" + decision.answer
            return decision.answer
        if state is not None:
            if state.pending_questions:
                questions = "；".join(state.pending_questions[:5])
                return (
                    "结合当前分析，以下信息仍待补充：\n"
                    + questions
                    + "\n你可以继续补充这些信息后让我重新分析，或直接追问某一冲突的政策依据。"
                )
            if state.analysis_summary:
                summary_text = state.to_analysis_summary_text()
                # When the state has structured requirements, include their
                # actual texts so the user can see recorded parameters rather
                # than a bare "needs more information" status.
                if state.requirements:
                    req_lines = []
                    for i, req in enumerate(state.requirements):
                        idx = i + 1
                        req_lines.append(f"{idx}. {req.original_text}")
                    summary_text = "\n".join(req_lines) + "\n\n" + summary_text
                return (
                    summary_text
                    + "\n\n你可以追问某一冲突对应的政策依据，或调整任务条件后让我重新分析。"
                )
        return "请补充你希望分析的区域、任务对象和目标，我会基于结构化流程继续分析。"

    @staticmethod
    def _unresolved_clarify_answer(
        unresolved_operations: list[dict[str, object]],
    ) -> str:
        """Compose the clarification answer for an all-unresolved turn (F2.9.3d §八).

        Never pretends the turn succeeded: lists each adjustment that could
        not be reconciled and asks the user to disambiguate the target.
        """
        if not unresolved_operations:
            return (
                "本轮调整暂无法确认对应到哪一项需求。"
                "请补充说明这些调整是针对哪一项任务（或所属部门），我会重新分析。"
            )
        lines: list[str] = []
        for op in unresolved_operations:
            fact_type = op.get("fact_type", "未知字段")
            raw_value = op.get("raw_value") or "未指定"
            reason = op.get("reason") or "无法匹配既有需求"
            lines.append(f"· {fact_type}（{raw_value}）：{reason}")
        return (
            f"本轮有 {len(lines)} 处调整暂无法确认，未纳入当前需求：\n"
            + "\n".join(lines)
            + "\n请补充说明这些调整是针对哪一项任务，或先新增该参数后重新提交。"
        )

    @staticmethod
    def _hydrate_request(
        request: AgentChatTurnRequest,
        state: ConversationState,
    ) -> AgentChatTurnRequest:
        """Enrich a request with restored state data.

        If the client sent no ``analysis_summary``, we back-fill it from the
        restored state's legacy text so the planner has useful context.
        """
        updates: dict[str, object] = {"conversation_state": state}
        if not request.analysis_summary and state.legacy_summary_text:
            updates["analysis_summary"] = state.legacy_summary_text
            logger.info(
                (
                    "[STAGE] REQUEST_HYDRATE_OK backfilled analysis_summary "
                    "from legacy_text (%d chars) for %r"
                ),
                len(state.legacy_summary_text),
                request.conversation_id,
            )
        return request.model_copy(update=updates)

    def _validate_current_message(self, request: AgentChatTurnRequest) -> None:
        report = self._security.evaluate(
            text=request.message,
            data_classification=request.data_classification,
            malware_status="clean",
        )
        if report.decision != "accept":
            code = report.reason_codes[0] if report.reason_codes else "AGENT_CONTENT_REJECTED"
            raise ConversationAgentError(
                status_code=422,
                code=code,
                message="Agent message failed the security precheck",
            )


# ---------------------------------------------------------------------------
# Stage-logging helpers
# ---------------------------------------------------------------------------


def _log_stage(
    stage: str,
    conversation_id: str,
    *,
    turn_id: int,
    extra: dict[str, object] | None = None,
) -> None:
    extra_str = _fmt_extra(extra)
    logger.info(
        "[STAGE] %s cid=%r turn=%d%s",
        stage,
        conversation_id,
        turn_id,
        extra_str,
    )


def _log_stage_failure(
    stage: str,
    conversation_id: str,
    *,
    turn_id: int,
    action: str | None,
    exception: dict[str, object],
) -> None:
    logger.error(
        "[STAGE] FAILED at %s cid=%r turn=%d action=%r\n"
        "  exception_type: %s\n"
        "  exception_message: %s\n"
        "  traceback (first relevant frame): %s",
        stage,
        conversation_id,
        turn_id,
        action,
        exception["type"],
        exception["message"],
        exception["first_frame"],
        exc_info=False,
    )
    # Also log the full traceback at debug level.
    logger.debug(
        "[STAGE] FAILED at %s — full traceback:\n%s",
        stage,
        exception["full_tb"],
    )


def _capture_exc() -> dict[str, object]:
    """Capture current exception details for structured logging."""
    exc_type, exc_value, exc_tb = sys.exc_info()
    tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
    # Find the first frame in project business code (app/).
    first_frame = ""
    for line in tb_lines:
        stripped = line.strip()
        if stripped and "app" in stripped.replace("\\", "/"):
            if "/app/" in stripped.replace("\\", "/") and not first_frame:
                first_frame = stripped
    return {
        "type": exc_type.__name__ if exc_type is not None else "Unknown",
        "message": str(exc_value) if exc_value is not None else "",
        "first_frame": first_frame or (tb_lines[-1].strip() if tb_lines else ""),
        "full_tb": "".join(tb_lines),
    }


def _fmt_extra(extra: dict[str, object] | None) -> str:
    if not extra:
        return ""
    parts = []
    for k, v in extra.items():
        if isinstance(v, list) and len(v) > 3:
            parts.append(f"{k}=[{len(v)} items]")
        elif isinstance(v, str) and len(v) > 80:
            parts.append(f"{k}={v[:80]!r}...")
        else:
            parts.append(f"{k}={v!r}")
    return " | " + " ".join(parts)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _publish_event(event_sink: AgentEventSink | None, event: AgentEvent) -> None:
    if event_sink is not None:
        await event_sink(event)


def _backfill_analysis_from_tracked_facts(
    analysis: object,
    tracked_facts: list[TrackedFact] | None,
) -> None:
    """Fill normalized operational fields from the authoritative fact state.

    The real interview model can occasionally omit a constraint from its draft
    even though the fact extractor captured it. UI answers, history, and exports
    must all consume the same complete state, so patch only missing structured
    fields before response generation and snapshot persistence.
    """
    normalized = getattr(analysis, "normalized_requirements", None)
    if not isinstance(normalized, list) or not tracked_facts:
        return

    facts_by_index: dict[int, list[TrackedFact]] = {}
    facts_by_actor: dict[str, list[TrackedFact]] = {}
    for tracked in tracked_facts:
        if (
            tracked.status == TrackedFactStatus.ACTIVE
            and tracked.requirement_index is not None
            and tracked.fact.raw_value
        ):
            facts_by_index.setdefault(tracked.requirement_index, []).append(tracked)
            if tracked.fact.actor:
                facts_by_actor.setdefault(tracked.fact.actor.strip(), []).append(tracked)

    for index, requirement in enumerate(normalized):
        if not isinstance(requirement, dict):
            continue
        department = str(requirement.get("department") or "").strip()
        facts = facts_by_actor.get(department) or facts_by_index.get(index, [])
        constraints = list(requirement.get("constraints") or [])
        if not any(_is_altitude_text(str(value)) for value in constraints):
            altitude = next(
                (item for item in facts if item.fact.fact_type == FactType.ALTITUDE_CONSTRAINT),
                None,
            )
            if altitude is not None:
                constraints.append(_fact_display_value(altitude))
                requirement["constraints"] = constraints


def _fact_display_value(tracked: TrackedFact) -> str:
    value = str(tracked.fact.raw_value or "").strip()
    unit = str(tracked.fact.unit or "").strip()
    if unit and unit not in value:
        number = value.lstrip("≤<>= ")
        prefix = value[: len(value) - len(number)]
        value = f"{prefix}{number}{unit}"
    if value.startswith("≤") and not value.endswith("以下"):
        value = f"{value[1:]}以下"
    return value


def _is_altitude_text(value: str) -> bool:
    return any(marker in value for marker in ("米", "m", "M")) and any(
        char.isdigit() for char in value
    )


def _previous_answer_from_state(state: object | None) -> str | None:
    """Extract a brief previous-answer summary from ConversationState."""
    if state is None:
        return None
    legacy = getattr(state, "legacy_summary_text", None)
    if legacy:
        return str(legacy)[:2000]
    summary = getattr(state, "analysis_summary", None)
    if summary is not None:
        to_text = getattr(state, "to_analysis_summary_text", None)
        if callable(to_text):
            return str(to_text())[:2000]
    return None


def _resolve_jurisdiction(
    *,
    decision: ConversationDecision,
    request: AgentChatTurnRequest,
) -> str:
    """Resolve the jurisdiction_id for policy search.

    Priority: planner decision → explicit location in current request
    → persisted conversation state location hints → default "national".
    """
    # 1. Planner already set a specific jurisdiction.
    if decision.jurisdiction_id and decision.jurisdiction_id != "national":
        return decision.jurisdiction_id

    # 2. Check current message for location hints.
    message_lower = request.message.lower()
    location_hints = {
        "jinan": ["济南", "jinan", "jn"],
        "shandong": ["山东", "shandong", "sd"],
    }
    for jid, hints in location_hints.items():
        if any(hint in message_lower for hint in hints):
            return jid

    # 3. Check conversation state for persisted primary jurisdiction
    #    (carried forward from earlier turns where location was explicit).
    state = request.conversation_state
    if state is not None:
        primary = getattr(state, "primary_jurisdiction", None)
        if primary and primary != "national":
            return str(primary)
    # 4. Fall back: scan conversation state text for location hints.
    if state is not None:
        summary = getattr(state, "legacy_summary_text", None) or ""
        summary_lower = summary.lower()
        for jid, hints in location_hints.items():
            if any(hint in summary_lower for hint in hints):
                return jid
        analysis = getattr(state, "analysis_summary", None)
        if analysis is not None:
            analysis_str = str(analysis).lower()
            for jid, hints in location_hints.items():
                if any(hint in analysis_str for hint in hints):
                    return jid

    # 5. Default.
    return decision.jurisdiction_id or "national"


def _policy_citations(result: PolicyEvidenceOutput) -> list[AgentCitation]:
    citations: list[AgentCitation] = []
    seen_ids: set[str] = set()
    # Prefer the page/version-aware objects when present.
    for ref in list(result.policy_evidence)[:10]:
        identity = str(ref.document_id)
        if identity in seen_ids:
            continue
        seen_ids.add(identity)
        locator = ref.locator
        locator_text = None
        if locator.locator_type.value == "page" and locator.page_start:
            locator_text = f"第{locator.page_start}页"
        elif locator.section_title:
            locator_text = locator.section_title
        citations.append(
            AgentCitation(
                source_kind="policy_library",
                title=ref.title,
                excerpt=ref.excerpt,
                source_url=ref.source_url,
                jurisdiction_id=_jurisdiction_label(ref, None),
                document_id=identity,
                policy_id=ref.policy_id,
                issuer="、".join(ref.issuing_authorities) or None,
                document_number=ref.document_number,
                locator=locator_text,
                page_start=locator.page_start,
                page_end=locator.page_end,
                support_status=ref.evidence_support_status.value,
            )
        )
    if citations:
        return citations

    seen_titles: set[str] = set()
    for item in list(getattr(result, "evidence", []))[:10]:
        title = item.title
        # Normalize Unicode to NFC for dedup — identical-looking titles may
        # differ in composition (NFC vs NFD) and escape set membership.
        norm_title = unicodedata.normalize("NFC", title).strip()
        # Dedup by normalized title for UI citation cards. Multiple chunks
        # from the same document remain in the evidence trace but show as
        # one card.
        if norm_title in seen_titles:
            continue
        seen_titles.add(norm_title)
        citations.append(
            AgentCitation(
                source_kind="policy_library",
                title=title,
                excerpt=item.quoted_summary,
                source_url=item.source_url,
                jurisdiction_id=item.jurisdiction_id,
                document_id=str(item.document_id),
                locator=item.chunk_id,
                support_status=("supported" if result.has_sufficient_evidence else "unverifiable"),
            )
        )
    return citations


def _persisted_policy_evidence(
    result: PolicyEvidenceOutput,
    citations: list[AgentCitation],
) -> list[PersistedPolicyEvidence]:
    """Convert adopted tool output into stable state/export objects."""
    citation_by_title = {citation.title: citation for citation in citations}
    persisted: list[PersistedPolicyEvidence] = []
    seen: set[str] = set()
    for ref in result.policy_evidence:
        identity = str(ref.document_id)
        if identity in seen:
            continue
        seen.add(identity)
        locator = ref.locator
        locator_text = None
        if locator.locator_type.value == "page" and locator.page_start:
            locator_text = f"第{locator.page_start}页"
        elif locator.section_title:
            locator_text = locator.section_title
        persisted.append(
            PersistedPolicyEvidence(
                evidence_id=ref.evidence_id,
                document_id=identity,
                policy_id=ref.policy_id,
                title=ref.title,
                issuer="、".join(ref.issuing_authorities) or None,
                document_number=ref.document_number,
                jurisdiction=_jurisdiction_label(ref, citation_by_title.get(ref.title)),
                locator=locator_text,
                page_start=locator.page_start,
                page_end=locator.page_end,
                source_url=ref.source_url,
                evidence_summary=ref.excerpt,
                support_status=ref.evidence_support_status.value,
            )
        )
    if persisted:
        return persisted
    # Legacy search output still has exact document identity, title, excerpt,
    # URL and jurisdiction. Adopt it honestly without inventing V2 metadata.
    for item in result.evidence:
        identity = str(item.document_id)
        if identity in seen:
            continue
        seen.add(identity)
        persisted.append(
            PersistedPolicyEvidence(
                evidence_id=f"{identity}:{item.chunk_id}",
                document_id=identity,
                title=item.title,
                jurisdiction=item.jurisdiction_id,
                source_url=item.source_url,
                evidence_summary=item.quoted_summary,
                # Legacy references do not carry per-document support review. A
                # high top score must not be broadcast to every candidate.
                support_status="unverifiable",
            )
        )
    return persisted


def _jurisdiction_label(ref: object, citation: AgentCitation | None) -> str | None:
    scope = getattr(ref, "jurisdiction_scope", None)
    if scope is not None:
        named = getattr(scope, "named_regions", []) or []
        if named:
            return str(named[0])
        if getattr(scope, "city_codes", None):
            return "jinan"
        if getattr(scope, "province_codes", None):
            return "shandong"
        if getattr(scope, "country_code", None):
            return "national"
    return citation.jurisdiction_id if citation else None


def _web_citations(result: WebSearchOutput) -> list[AgentCitation]:
    return [
        AgentCitation(
            source_kind="public_web",
            title=item.title,
            excerpt=item.snippet,
            source_url=item.url,
            jurisdiction_id=None,
        )
        for item in list(getattr(result, "results", []))[:10]
    ]


def _policy_context(result: PolicyEvidenceOutput, citation_count: int) -> str:
    status = result.status
    return f"政策知识库检索状态={status}，可引用资料={citation_count} 条。"


def _web_context(result: WebSearchOutput, citation_count: int) -> str:
    status = result.status
    return f"公开网站检索状态={status}，已校验来源={citation_count} 条。"
