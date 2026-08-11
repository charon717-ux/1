"""Integration tests for the F2.7 ConversationStateStore multi-turn flow.

Verifies that:
1. First turn (analyze) saves state — requirements, analysis summary, evidence,
   pending questions.
2. Second turn auto-restores state when the client sends only conversation_id +
   message (no analysis_summary).
3. The agent reads the restored state (analysis_summary is back-filled).
4. Deterministic planner correctly picks reanalyze on the second turn using
   the restored context.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.agents.conversation_planner import (
    ConversationDecision,
    DeterministicConversationPlanner,
)
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse, AgentHistoryMessage
from app.schemas.atomic_fact import TrackedFact
from app.schemas.conversation_state import (
    AnalysisResultSummary,
    ConversationState,
    EvidenceSummary,
    ExtractedRequirement,
)
from app.schemas.hybrid_api import HybridAnalysisUsage, HybridConflictAnalysisResponse
from app.schemas.pipeline import RequirementPipelineRequest, RequirementPipelineResponse
from app.schemas.semantic_conflict import (
    CoordinationSuggestion,
    CoordinationSuggestionType,
    FinalStatus,
)
from app.schemas.web_search import WebSearchArgs, WebSearchOutput
from app.services.conversation_agent import (
    ConversationAgentService,
)

# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


class StubStateStore:
    """In-memory state store for testing — implements ConversationStateStoreProto."""

    def __init__(self) -> None:
        self._states: dict[str, ConversationState] = {}
        self.save_calls: list[ConversationState] = []
        self.load_calls: list[str] = []

    async def load(self, conversation_id: str) -> ConversationState | None:
        self.load_calls.append(conversation_id)
        return self._states.get(conversation_id)

    async def save_from_turn(
        self,
        conversation_id: str,
        turn_index: int,
        message: str,
        response: AgentChatTurnResponse,
        *,
        tracked_facts: list[TrackedFact] | None = None,
    ) -> ConversationState:
        # Delegate to the real store's logic for building the state object,
        # but persist in memory instead of SQLite.
        now = datetime.now(UTC)
        prior = self._states.get(conversation_id)
        # F2.9.3c: None = "do not update facts" → preserve prior facts.
        if tracked_facts is None and prior is not None and prior.facts:
            tracked_facts = prior.facts
        state = ConversationState(
            conversation_id=conversation_id,
            turn_index=turn_index,
            last_action=response.action,
            original_message=message,
            requirements=_build_stub_requirements(response),
            analysis_summary=_build_stub_analysis_summary(response),
            evidence=_build_stub_evidence(response),
            legacy_summary_text=_build_stub_legacy_text(response),
            pending_questions=_build_stub_pending_questions(response),
            facts=tracked_facts if tracked_facts is not None else [],
            created_at=now,
            updated_at=now,
        )
        self._states[conversation_id] = state
        self.save_calls.append(state)
        return state


class StubPlanner:
    """Planner that returns a fixed decision and records calls."""

    def __init__(self, decisions: list[ConversationDecision]) -> None:
        self._decisions = list(decisions)
        self.calls: list[AgentChatTurnRequest] = []

    async def decide(self, request: AgentChatTurnRequest) -> ConversationDecision:
        self.calls.append(request)
        if not self._decisions:
            return ConversationDecision(action="answer", answer="默认回答")
        return self._decisions.pop(0)

    async def compose_answer(
        self,
        request: AgentChatTurnRequest,
        decision: ConversationDecision,
        tool_context: str,
    ) -> str:
        return f"已基于 {decision.action} 答复。"


class StubPipeline:
    """Pipeline that records calls and returns a pre-built response."""

    def __init__(self) -> None:
        self.calls: list[RequirementPipelineRequest] = []

    async def run(
        self, request: RequirementPipelineRequest
    ) -> RequirementPipelineResponse:
        self.calls.append(request)
        return RequirementPipelineResponse(
            pipeline_id="pip-stub",
            created_at=datetime.now(UTC),
            requirements=request.requirements,
            draft_ids=["draft-1", "draft-2"],
            sessions=[],
            analysis=HybridConflictAnalysisResponse(
                analysis_id="hyb-stub",
                analyzed_at=datetime.now(UTC),
                requirement_ids=["req-1", "req-2"],
                requirement_count=len(request.requirements),
                final_status=FinalStatus.COMPLETED,
                usage=HybridAnalysisUsage(),
                merged_relations=[
                    {"relation_id": "rel-1", "type": "temporal_overlap"}
                ],
                issues=[
                    {"description": "时间重叠风险需人工确认"},
                    {"description": "高度区间存在冲突"},
                ],
                coordination_suggestions=[
                    CoordinationSuggestion(
                        suggestion_type=CoordinationSuggestionType.ADJUST_TIME_WINDOW,
                        suggested_action="建议协调时间窗口",
                    ),
                ],
            ),
        )


class StubPolicySearch:
    async def search(self, args: object) -> object:
        return type(
            "PolicyResult",
            (),
            {"status": "none", "evidence": [], "policy_evidence": []},
        )()


class StubWebSearch:
    async def search(self, args: WebSearchArgs) -> WebSearchOutput:
        return WebSearchOutput(query=args.query, status="none")


# ---------------------------------------------------------------------------
# Helpers for building state from a response (mirrors ConversationStateStore)
# ---------------------------------------------------------------------------


def _build_stub_requirements(
    response: AgentChatTurnResponse,
) -> list[ExtractedRequirement]:
    if response.pipeline is None:
        return []
    return [
        ExtractedRequirement(
            index=i,
            original_text=req,
            draft_id=(
                response.pipeline.draft_ids[i]
                if i < len(response.pipeline.draft_ids)
                else None
            ),
        )
        for i, req in enumerate(response.pipeline.requirements)
    ]


def _build_stub_analysis_summary(
    response: AgentChatTurnResponse,
) -> AnalysisResultSummary | None:
    if response.pipeline is None:
        return None
    analysis = response.pipeline.analysis
    return AnalysisResultSummary(
        final_status=analysis.final_status.value,
        requirement_count=analysis.requirement_count,
        relation_count=len(analysis.merged_relations),
        issue_count=len(analysis.issues),
        suggestion_count=len(analysis.coordination_suggestions),
        top_suggestions=[
            s.suggested_action for s in analysis.coordination_suggestions[:3]
        ],
        requires_human_confirmation=analysis.requires_human_confirmation,
        error_code=analysis.error_code,
    )


def _build_stub_evidence(
    response: AgentChatTurnResponse,
) -> EvidenceSummary | None:
    if response.pipeline is None or response.pipeline.analysis.evidence_review is None:
        return None
    return EvidenceSummary(
        status="none",
        hit_count=0,
        top_titles=[],
        jurisdiction_ids=[],
    )


def _build_stub_pending_questions(
    response: AgentChatTurnResponse,
) -> list[str]:
    if response.pipeline is None:
        return []
    return [
        issue.get("description", "")
        for issue in response.pipeline.analysis.issues
        if isinstance(issue, dict)
    ][:10]


def _build_stub_legacy_text(response: AgentChatTurnResponse) -> str | None:
    if response.pipeline is None:
        return response.answer[:4000]
    analysis = response.pipeline.analysis
    return (
        f"状态={analysis.final_status.value}；"
        f"需求 {analysis.requirement_count} 条"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_first_turn_saves_state() -> None:
    """After a first-turn analyze, the state store receives a save call."""
    store = StubStateStore()
    planner = StubPlanner([
        ConversationDecision(
            action="analyze",
            execution_summary="首次分析低空冲突",
        ),
    ])
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-state-1",
            message="分析济南起步区无人机物流冲突",
        )
    )

    assert result.action == "analyze"
    assert result.pipeline is not None
    # State must have been saved
    assert len(store.save_calls) == 1
    saved = store.save_calls[0]
    assert saved.conversation_id == "conv-state-1"
    assert saved.turn_index == 0
    assert saved.last_action == "analyze"
    assert len(saved.requirements) == 1
    # F2.9: the RequirementResolver derives the requirement set from the user
    # message (single task → whole message); the planner no longer backfills it.
    assert saved.requirements[0].original_text == "分析济南起步区无人机物流冲突"
    assert saved.analysis_summary is not None
    assert saved.analysis_summary.final_status == "completed"
    assert saved.analysis_summary.relation_count == 1
    assert saved.analysis_summary.issue_count == 2
    assert len(saved.pending_questions) == 2
    assert "时间重叠风险需人工确认" in saved.pending_questions
    assert saved.legacy_summary_text is not None


@pytest.mark.asyncio
async def test_second_turn_restores_state_without_client_summary() -> None:
    """Second turn: client sends only conversation_id + message — no analysis_summary.

    The backend should auto-restore state and the planner should see the
    restored analysis_summary.
    """
    store = StubStateStore()
    # Pre-populate the store with a saved state (simulating a completed first turn)
    pre_saved = ConversationState(
        conversation_id="conv-state-2",
        turn_index=0,
        last_action="analyze",
        original_message="分析济南起步区无人机物流冲突",
        requirements=[
            ExtractedRequirement(
                index=0,
                original_text="物流配送每天9:00-11:00高度120米以下",
                draft_id="draft-1",
            ),
            ExtractedRequirement(
                index=1,
                original_text="公安巡检9:30-10:30高度100-130米",
                draft_id="draft-2",
            ),
        ],
        analysis_summary=AnalysisResultSummary(
            final_status="completed",
            requirement_count=2,
            relation_count=1,
            issue_count=2,
            suggestion_count=0,
        ),
        evidence=EvidenceSummary(status="none", hit_count=0),
        legacy_summary_text="状态=completed；需求 2 条",
        pending_questions=["时间重叠风险需人工确认"],
    )
    store._states["conv-state-2"] = pre_saved

    planner = StubPlanner([
        ConversationDecision(
            action="reanalyze",
            execution_summary="用户修改了时间条件，重新分析",
        ),
    ])
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # Second turn: NO analysis_summary, NO history
    result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-state-2",
            message="修改物流配送时间到下午14:00-16:00",
            # Note: no analysis_summary, no conversation_state sent
        )
    )

    # The state should have been loaded
    assert len(store.load_calls) == 1
    assert store.load_calls[0] == "conv-state-2"

    # The planner should have received a request enriched with the
    # restored analysis_summary
    assert len(planner.calls) == 1
    planner_request = planner.calls[0]
    assert planner_request.analysis_summary is not None, (
        "Planner should see the restored analysis_summary, but got None. "
        "State hydration failed."
    )
    assert "completed" in (planner_request.analysis_summary or "")
    assert "需求 2 条" in (planner_request.analysis_summary or "")

    # The request should also carry the structured conversation_state
    assert planner_request.conversation_state is not None
    assert planner_request.conversation_state.turn_index == 0
    assert len(planner_request.conversation_state.requirements) == 2

    # Result
    assert result.action == "reanalyze"
    # State should be saved again (turn 1)
    assert len(store.save_calls) == 1
    saved_turn1 = store.save_calls[0]
    assert saved_turn1.turn_index == 1
    assert saved_turn1.last_action == "reanalyze"


@pytest.mark.asyncio
async def test_second_turn_with_deterministic_planner_and_restored_state() -> None:
    """Full flow with the real DeterministicConversationPlanner.

    First turn: analyze. Second turn: "调整时间" keyword triggers reanalyze.
    The deterministic planner reanalyze path uses the history AND the
    restored analysis_summary.
    """
    store = StubStateStore()
    planner = DeterministicConversationPlanner()
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # --- Turn 1: first analysis ---
    turn1_result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-det-1",
            message=(
                "我是济南低空经济管理部门工作人员，计划在起步区开展无人机物流配送："
                "每天9:00-11:00，高度120米以下。请分析潜在冲突。"
            ),
        )
    )
    assert turn1_result.action == "analyze"
    assert len(store.save_calls) == 1  # state saved

    # --- Turn 2: only send conversation_id + message ---
    # Simulate what happens after state is persisted — the frontend
    # sends only conversation_id + message with no analysis_summary
    turn2_result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-det-1",
            message="调整物流配送时间到下午14:00-16:00",
            # No analysis_summary, no history — backend restores state
        )
    )

    # Deterministic planner: "调整" keyword → reanalyze
    assert turn2_result.action == "reanalyze", (
        f"Expected reanalyze, got {turn2_result.action}. "
        f"The deterministic planner should detect '调整' keyword."
    )
    assert turn2_result.pipeline is not None
    # Pipeline should have been called twice (once per turn)
    assert len(pipeline.calls) == 2


@pytest.mark.asyncio
async def test_client_can_still_send_analysis_summary_for_backward_compat() -> None:
    """When the client sends analysis_summary, it takes priority over restored state."""
    store = StubStateStore()
    # Pre-populate store with old state
    store._states["conv-bc-1"] = ConversationState(
        conversation_id="conv-bc-1",
        turn_index=0,
        last_action="analyze",
        original_message="旧分析",
        requirements=[],
        analysis_summary=AnalysisResultSummary(
            final_status="completed",
            requirement_count=2,
            relation_count=1,
            issue_count=0,
            suggestion_count=0,
        ),
        legacy_summary_text="旧摘要：需求 2 条",
    )

    planner = StubPlanner([
        ConversationDecision(
            action="search_policy",
            query="政策查询",
            execution_summary="查询政策",
        ),
    ])
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=StubPipeline(),
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-bc-1",
            message="查询济南最新政策",
            analysis_summary="客户端提供的摘要：手动指定",
        )
    )

    # The planner should receive the client's analysis_summary, not the
    # restored one
    planner_request = planner.calls[0]
    assert planner_request.analysis_summary == "客户端提供的摘要：手动指定"
    # But conversation_state should still be available
    assert planner_request.conversation_state is not None


@pytest.mark.asyncio
async def test_no_state_store_does_not_break_existing_flow() -> None:
    """Without a state store, the service works as before (backward compat)."""
    planner = StubPlanner([
        ConversationDecision(
            action="analyze",
            execution_summary="分析",
        ),
    ])
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=None,  # <-- no store
    )

    result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-no-store",
            message="分析需求",
            analysis_summary=None,
        )
    )

    assert result.action == "analyze"
    # Planner should get None analysis_summary (no store to restore from)
    assert planner.calls[0].analysis_summary is None


@pytest.mark.asyncio
async def test_state_save_failure_does_not_break_response() -> None:
    """If saving state fails, the response is still returned successfully."""

    class FailingStore:
        async def load(self, conversation_id: str) -> None:
            return None

        async def save_from_turn(
            self,
            conversation_id: str,
            turn_index: int,
            message: str,
            response: AgentChatTurnResponse,
            *,
            tracked_facts: list[TrackedFact] | None = None,
        ) -> None:
            raise RuntimeError("Database is down")

    planner = StubPlanner([
        ConversationDecision(
            action="answer",
            answer="已回答",
            execution_summary="直接回答",
        ),
    ])
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=StubPipeline(),
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=FailingStore(),
    )

    # Should NOT raise — save failure is logged but doesn't fail the turn
    result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-fail",
            message="你好",
        )
    )

    assert result.action == "answer"
    assert result.answer == "已回答"


@pytest.mark.asyncio
async def test_conversation_state_schema_roundtrip() -> None:
    """ConversationState can be serialized to JSON and back."""
    state = ConversationState(
        conversation_id="conv-rt",
        turn_index=2,
        last_action="reanalyze",
        original_message="修改时间",
        requirements=[
            ExtractedRequirement(
                index=0,
                original_text="需求1",
                normalized_text='{"time": "9:00-11:00"}',
                draft_id="draft-1",
            ),
        ],
        analysis_summary=AnalysisResultSummary(
            final_status="completed",
            requirement_count=2,
            relation_count=1,
            issue_count=2,
            suggestion_count=1,
            top_suggestions=["建议协调时间"],
            requires_human_confirmation=True,
            error_code=None,
        ),
        evidence=EvidenceSummary(
            status="passed",
            hit_count=3,
            top_titles=["CCAR-91 第X条"],
            jurisdiction_ids=["jinan"],
        ),
        legacy_summary_text="旧摘要",
        pending_questions=["需确认时间"],
    )

    # Round-trip through JSON
    json_str = state.model_dump_json()
    restored = ConversationState.model_validate_json(json_str)

    assert restored.conversation_id == "conv-rt"
    assert restored.turn_index == 2
    assert restored.last_action == "reanalyze"
    assert len(restored.requirements) == 1
    assert restored.requirements[0].normalized_text == '{"time": "9:00-11:00"}'
    assert restored.analysis_summary is not None
    assert restored.analysis_summary.final_status == "completed"
    assert restored.evidence is not None
    assert restored.evidence.hit_count == 3
    assert restored.pending_questions == ["需确认时间"]
    # to_analysis_summary_text
    text = restored.to_analysis_summary_text()
    assert "completed" in text
    assert "需求 2 条" in text


# ---------------------------------------------------------------------------
# F2.7d — Planner recognition of requirement modifications (multi-turn)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deterministic_planner_detects_modify_altitude():
    """Turn 1: analyze 物流120米 + 公安巡检. Turn 2: "物流任务高度改为80米以下" → reanalyze.

    This is the exact failure case from the bug report:
    '改为' was NOT in the keyword list — only '改成' was.
    """
    store = StubStateStore()
    planner = DeterministicConversationPlanner()
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # Turn 1: first analysis
    t1 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-alt-1",
            message=(
                "物流配送每天9:00-11:00高度120米以下\n\n"
                "公安巡检9:30-10:30高度100-130米"
            ),
        )
    )
    assert t1.action == "analyze"
    assert len(store.save_calls) == 1

    # Turn 2: modify altitude using "改为" (was the failing keyword)
    t2 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-alt-1",
            message="物流任务高度改为80米以下",
        )
    )

    assert t2.action == "reanalyze", (
        f"Expected reanalyze for '改为' keyword, got {t2.action}. "
        f"Deterministic planner should detect altitude modification as reanalyze."
    )
    assert t2.pipeline is not None
    assert len(pipeline.calls) == 2


@pytest.mark.asyncio
async def test_deterministic_planner_detects_modify_time():
    """Turn 1: analyze 2 tasks. Turn 2: "公安巡检时间调整为下午" → reanalyze."""
    store = StubStateStore()
    planner = DeterministicConversationPlanner()
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # Turn 1
    t1 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-time-1",
            message=(
                "物流配送每天9:00-11:00高度120米以下\n\n"
                "公安巡检9:30-10:30高度100-130米"
            ),
        )
    )
    assert t1.action == "analyze"
    assert len(store.save_calls) == 1

    # Turn 2: modify time
    t2 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-time-1",
            message="公安巡检时间调整为下午14:00-15:00",
        )
    )

    assert t2.action == "reanalyze", (
        f"Expected reanalyze for '调整' keyword, got {t2.action}."
    )
    assert t2.pipeline is not None
    assert len(pipeline.calls) == 2


@pytest.mark.asyncio
async def test_deterministic_planner_detects_add_requirement():
    """Turn 1: analyze 2 tasks. Turn 2: "增加消防巡检需求" → reanalyze.

    '增加' was NOT in the original keyword list — this verifies the fix.
    """
    store = StubStateStore()
    planner = DeterministicConversationPlanner()
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # Turn 1
    t1 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-add-1",
            message=(
                "物流配送每天9:00-11:00高度120米以下\n\n"
                "公安巡检9:30-10:30高度100-130米"
            ),
        )
    )
    assert t1.action == "analyze"
    assert len(store.save_calls) == 1

    # Turn 2: add a new requirement
    t2 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-add-1",
            message="增加消防巡检任务，每天8:00-18:00高度60米以下",
        )
    )

    assert t2.action == "reanalyze", (
        f"Expected reanalyze for '增加' keyword, got {t2.action}. "
        f"'增加' should trigger reanalyze path."
    )
    assert t2.pipeline is not None
    assert len(pipeline.calls) == 2


@pytest.mark.asyncio
async def test_deterministic_planner_detects_delete_requirement():
    """Turn 1: analyze 2 tasks. Turn 2: "删除公安巡检" → reanalyze.

    '删除' was NOT in the original keyword list — this verifies the fix.
    """
    store = StubStateStore()
    planner = DeterministicConversationPlanner()
    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=planner,
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=store,
    )

    # Turn 1
    t1 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-del-1",
            message=(
                "物流配送每天9:00-11:00高度120米以下\n\n"
                "公安巡检9:30-10:30高度100-130米"
            ),
        )
    )
    assert t1.action == "analyze"
    assert len(store.save_calls) == 1

    # Turn 2: delete a requirement
    t2 = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-del-1",
            message="删除公安巡检需求，只保留物流配送",
        )
    )

    assert t2.action == "reanalyze", (
        f"Expected reanalyze for '删除' keyword, got {t2.action}. "
        f"'删除' should trigger reanalyze path."
    )
    assert t2.pipeline is not None
    assert len(pipeline.calls) == 2


@pytest.mark.parametrize(
    "message,expected",
    [
        # Altitude modifications
        ("物流任务高度改为80米以下", "reanalyze"),
        ("物流任务高度改成80米以下", "reanalyze"),
        ("物流任务高度降低到60米", "reanalyze"),
        ("物流任务高度提高到150米", "reanalyze"),
        ("物流任务高度变为100米", "reanalyze"),
        # Time modifications
        ("公安巡检时间修改到下午14:00", "reanalyze"),
        ("巡检时间变更到周末", "reanalyze"),
        # Additions
        ("增加消防巡检需求", "reanalyze"),
        ("添加新的巡检任务", "reanalyze"),
        ("补充一条测绘需求", "reanalyze"),
        ("新增无人机测绘任务", "reanalyze"),
        # Deletions
        ("删除公安巡检", "reanalyze"),
        ("移除巡检需求", "reanalyze"),
        ("去掉物流配送", "reanalyze"),
        ("取消巡检任务", "reanalyze"),
        ("只保留物流配送", "reanalyze"),
        # Re-analysis requests
        ("重新分析一下", "reanalyze"),
        ("重新评估冲突", "reanalyze"),
        # Non-modification: should not be reanalyze
        # "最新" triggers search_web before search_policy — correct priority
        ("查询济南最新低空政策", "search_web"),
        ("济南无人机法规有哪些", "search_policy"),
    ],
)
@pytest.mark.asyncio
async def test_deterministic_planner_keyword_coverage(message: str, expected: str):
    """Parameterized test: all modification expressions map to reanalyze.

    Also verifies that non-modification queries (policy, regulations)
    are NOT misclassified as reanalyze.
    """
    planner = DeterministicConversationPlanner()
    request = AgentChatTurnRequest(
        conversation_id="conv-kw",
        message=message,
        history=[
            AgentHistoryMessage(role="user", content="物流配送每天9:00-11:00高度120米以下"),
            AgentHistoryMessage(role="assistant", content="已完成冲突分析，存在时间重叠风险。"),
        ],
        analysis_summary="状态=completed；需求 2 条；关系 1 项",
    )
    decision = await planner.decide(request)
    assert decision.action == expected, (
        f"Message {message!r}: expected {expected}, got {decision.action}. "
        f"Deterministic planner keyword list may be missing {message!r}."
    )
