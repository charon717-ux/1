"""Integration tests for multi-turn Agent Chat (F2.7).

Validates the full flow: first turn analyze → second turn reanalyze, including:

* SSE event ordering (planning → tool_start → tool_complete → answer → complete)
* Action transitions (analyze → reanalyze)
* Error propagation with real exception details
* History and analysis_summary correctness across turns

These tests use the deterministic planner so we can assert exact actions
without depending on a live LLM.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.agents.conversation_planner import (
    LLMConversationPlanner,
    _extract_json_from_llm_response,
)
from app.api.dependencies import get_conversation_agent_service
from app.config import Settings
from app.llm.base import LLMClient, LLMRequest, LLMResponse, ModelInvocationError
from app.main import create_app
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse, AgentEvent
from app.services.conversation_agent import ConversationAgentService, PolicySearchAdapter
from app.services.requirement_pipeline_service import RequirementPipelineService
from app.schemas.pipeline import RequirementPipelineRequest, RequirementPipelineResponse
from app.schemas.hybrid_api import (
    HybridAnalysisUsage,
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.semantic_conflict import FinalStatus
from app.tools.policy_evidence_tool import SearchPolicyEvidenceTool


# ---------------------------------------------------------------------------
# Helpers: parse SSE text into structured events
# ---------------------------------------------------------------------------

def parse_sse_events(text: str) -> list[tuple[str, dict]]:
    """Parse a full SSE response text into (event_name, data_dict) pairs."""
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        lines = block.strip().split("\n")
        event_name = None
        data = None
        for line in lines:
            if line.startswith("event: "):
                event_name = line[7:]
            elif line.startswith("data: "):
                import json

                data = json.loads(line[6:])
        if event_name and data is not None:
            events.append((event_name, data))
    return events


# ---------------------------------------------------------------------------
# Stub pipeline that returns a realistic analysis for both turns
# ---------------------------------------------------------------------------

class StubPipeline:
    """Returns a pre-built analysis response; tracks calls for assertions."""

    def __init__(self) -> None:
        self.calls: list[RequirementPipelineRequest] = []

    async def run(self, request: RequirementPipelineRequest) -> RequirementPipelineResponse:
        self.calls.append(request)
        return RequirementPipelineResponse(
            pipeline_id="pip-stub-0001",
            created_at="2026-08-09T00:00:00Z",
            requirements=list(request.requirements),
            draft_ids=["draft-a", "draft-b"],
            sessions=[],
            analysis=HybridConflictAnalysisResponse(
                analysis_id="hyb-stub-0001",
                analyzed_at="2026-08-09T00:00:00Z",
                requirement_ids=["draft-a", "draft-b"],
                requirement_count=2,
                final_status=FinalStatus.COMPLETED,
                usage=HybridAnalysisUsage(),
            ),
            notes=[],
            web_search_used=False,
        )


# ---------------------------------------------------------------------------
# Multi-turn stub agent: returns analyze on turn 1, reanalyze on turn 2
# ---------------------------------------------------------------------------

class MultiTurnStubAgent:
    """Simulates the real ConversationAgentService with action-aware behavior.

    Turn 1 (no history, no analysis_summary): action=analyze, run pipeline.
    Turn 2 (has history, has analysis_summary, user asks to modify): action=reanalyze.
    """

    def __init__(self) -> None:
        self.pipeline = StubPipeline()
        self.turns: list[AgentChatTurnRequest] = []

    async def run_turn(
        self,
        request: AgentChatTurnRequest,
        *,
        event_sink=None,
    ) -> AgentChatTurnResponse:
        self.turns.append(request)
        has_history = len(request.history) > 0

        # --- Turn 1: first analysis ---
        if not has_history and not request.analysis_summary:
            action = "analyze"
            events = [
                AgentEvent(kind="planning", label="判断任务意图", detail="识别为新的低空任务", status="completed"),
                AgentEvent(kind="tool", label="运行需求工程工作流", detail="结构化抽取与分析", status="running", tool_name="run_requirement_pipeline"),
            ]
            for event in events:
                if event_sink:
                    await event_sink(event)

            pipeline = await self.pipeline.run(
                RequirementPipelineRequest(
                    requirements=[request.message],
                    enable_semantic_analysis=False,
                    enable_policy_evidence=True,
                    require_human_confirmation=True,
                )
            )

            tool_complete = AgentEvent(
                kind="tool", label="运行需求工程工作流",
                detail="结构化抽取、确定性分析、政策证据与人工门禁",
                status="completed", tool_name="run_requirement_pipeline",
            )
            analysis_event = AgentEvent(
                kind="analysis", label="完成结构化分析",
                detail="状态 completed；需求 2 条；工具调用 3 次",
            )
            answer_event = AgentEvent(kind="answer", label="形成可继续追问的答复")
            for event in [tool_complete, analysis_event, answer_event]:
                events.append(event)
                if event_sink:
                    await event_sink(event)

            return AgentChatTurnResponse(
                conversation_id=request.conversation_id,
                action=action,
                answer="分析完成：已处理 2 条需求。你可以继续追问政策依据、风险变化或补充新的任务条件。",
                events=events,
                pipeline=pipeline,
            )

        # --- Turn 2: reanalyze (user modifies conditions) ---
        reanalyze_keywords = ("调整", "改成", "去掉", "取消", "只保留", "重新分析")
        if has_history and any(kw in request.message for kw in reanalyze_keywords):
            action = "reanalyze"
            events = [
                AgentEvent(kind="planning", label="判断任务意图", detail="用户修改了任务条件，准备重新分析", status="completed"),
                AgentEvent(kind="tool", label="运行需求工程工作流", detail="基于更新需求重新分析", status="running", tool_name="run_requirement_pipeline"),
            ]
            for event in events:
                if event_sink:
                    await event_sink(event)

            # Reconstruct full requirements from history + new message
            original = request.history[0].content if request.history else request.message
            updated_reqs = [original, f"修改：{request.message}"]
            pipeline = await self.pipeline.run(
                RequirementPipelineRequest(
                    requirements=updated_reqs,
                    enable_semantic_analysis=False,
                    enable_policy_evidence=True,
                    require_human_confirmation=True,
                )
            )

            tool_complete = AgentEvent(
                kind="tool", label="运行需求工程工作流",
                detail="重新分析完成",
                status="completed", tool_name="run_requirement_pipeline",
            )
            analysis_event = AgentEvent(
                kind="analysis", label="完成结构化分析",
                detail="状态 completed；需求 2 条；工具调用 3 次",
            )
            answer_event = AgentEvent(kind="answer", label="形成可继续追问的答复")
            for event in [tool_complete, analysis_event, answer_event]:
                events.append(event)
                if event_sink:
                    await event_sink(event)

            return AgentChatTurnResponse(
                conversation_id=request.conversation_id,
                action=action,
                answer="重新分析完成：调整时间后冲突风险降低。",
                events=events,
                pipeline=pipeline,
            )

        # --- Fallback: answer ---
        events = [AgentEvent(kind="answer", label="形成答复", status="completed")]
        if event_sink:
            await event_sink(events[0])
        return AgentChatTurnResponse(
            conversation_id=request.conversation_id,
            action="answer",
            answer="我会结合当前会话和可用工具继续回答。",
            events=events,
        )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def multi_turn_client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(_env_file=None, environment="test"))
    stub = MultiTurnStubAgent()
    app.dependency_overrides[get_conversation_agent_service] = lambda: stub
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Tests: multi-turn SSE flow
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_multi_turn_first_analyze_then_reanalyze_via_sse(
    multi_turn_client: AsyncClient,
) -> None:
    """Full multi-turn flow: turn 1 analyze → turn 2 reanalyze via SSE."""

    # --- Turn 1: new low-altitude conflict analysis ---
    turn1_response = await multi_turn_client.post(
        "/api/agent-chat/turn/stream",
        json={
            "conversation_id": "conv-mt-001",
            "message": (
                "我是济南低空经济管理部门工作人员，计划在起步区开展无人机物流配送："
                "每天9:00-11:00，高度120米以下；"
                "公安部门计划9:30-10:30开展无人机巡检，高度100-130米。"
                "请分析潜在冲突。"
            ),
            "history": [],
            "analysis_summary": None,
        },
    )

    assert turn1_response.status_code == 200
    assert turn1_response.headers["content-type"].startswith("text/event-stream")

    turn1_events = parse_sse_events(turn1_response.text)
    event_names = [name for name, _ in turn1_events]

    # Verify event ordering for turn 1
    assert "agent_event" in event_names, f"Expected agent_event in turn 1, got: {event_names}"
    assert "complete" in event_names, f"Expected complete in turn 1, got: {event_names}"
    assert "error" not in event_names, f"Got unexpected error in turn 1: {turn1_events}"

    # Verify the complete event has action=analyze
    complete_data = next(data for name, data in turn1_events if name == "complete")
    assert complete_data["action"] == "analyze", f"Expected analyze, got {complete_data['action']}"
    assert complete_data["conversation_id"] == "conv-mt-001"
    assert "分析完成" in complete_data["answer"]
    assert complete_data["pipeline"] is not None, "Turn 1 should return a pipeline"

    # Verify agent events include planning, tool, analysis, answer
    agent_events = [data for name, data in turn1_events if name == "agent_event"]
    event_kinds = [e["kind"] for e in agent_events]
    for expected in ("planning", "tool", "analysis", "answer"):
        assert expected in event_kinds, f"Turn 1 missing {expected} in {event_kinds}"

    # --- Turn 2: user modifies time conditions ---
    turn2_response = await multi_turn_client.post(
        "/api/agent-chat/turn/stream",
        json={
            "conversation_id": "conv-mt-001",
            "message": "如果公安巡检调整到下午14:00-15:00，风险是否降低？",
            "history": [
                {
                    "role": "user",
                    "content": (
                        "我是济南低空经济管理部门工作人员，计划在起步区开展无人机物流配送："
                        "每天9:00-11:00，高度120米以下；"
                        "公安部门计划9:30-10:30开展无人机巡检，高度100-130米。"
                        "请分析潜在冲突。"
                    ),
                },
                {
                    "role": "assistant",
                    "content": "分析完成：已处理 2 条需求，当前状态为 completed。",
                },
            ],
            "analysis_summary": (
                "当前分析状态：completed。需求 2 条，关系 1 项，待确认问题 0 项。"
                "协调建议：建议错开时间窗口；建议重新协商高度范围"
            ),
        },
    )

    assert turn2_response.status_code == 200
    assert turn2_response.headers["content-type"].startswith("text/event-stream")

    turn2_events = parse_sse_events(turn2_response.text)
    turn2_event_names = [name for name, _ in turn2_events]

    assert "complete" in turn2_event_names, f"Turn 2 missing complete: {turn2_event_names}"
    assert "error" not in turn2_event_names, f"Turn 2 got error: {turn2_events}"

    complete2 = next(data for name, data in turn2_events if name == "complete")
    assert complete2["action"] == "reanalyze", (
        f"Expected reanalyze on turn 2, got {complete2['action']}. "
        f"Events: {[(n, d.get('label','')) for n, d in turn2_events]}"
    )
    assert complete2["conversation_id"] == "conv-mt-001"
    assert "重新分析" in complete2["answer"]
    assert complete2["pipeline"] is not None, "Turn 2 should return a pipeline"

    # Verify SSE events include planning, tool, analysis, answer
    turn2_agent_events = [data for name, data in turn2_events if name == "agent_event"]
    turn2_kinds = [e["kind"] for e in turn2_agent_events]
    for expected in ("planning", "tool", "analysis", "answer"):
        assert expected in turn2_kinds, f"Turn 2 missing {expected} in {turn2_kinds}"


@pytest.mark.asyncio
async def test_multi_turn_via_non_stream_endpoint(
    multi_turn_client: AsyncClient,
) -> None:
    """Multi-turn flow via the non-streaming endpoint."""

    # Turn 1
    r1 = await multi_turn_client.post(
        "/api/agent-chat/turn",
        json={
            "conversation_id": "conv-mt-002",
            "message": "分析济南起步区无人机物流方案",
            "history": [],
            "analysis_summary": None,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["action"] == "analyze"
    assert r1.json()["pipeline"] is not None

    # Turn 2
    r2 = await multi_turn_client.post(
        "/api/agent-chat/turn",
        json={
            "conversation_id": "conv-mt-002",
            "message": "调整巡检时间到下午14:00-15:00",
            "history": [
                {"role": "user", "content": "分析济南起步区无人机物流方案"},
                {"role": "assistant", "content": "分析完成。"},
            ],
            "analysis_summary": "当前分析状态：completed。需求 2 条。",
        },
    )
    assert r2.status_code == 200
    assert r2.json()["action"] == "reanalyze"
    assert r2.json()["pipeline"] is not None


@pytest.mark.asyncio
async def test_sse_error_propagates_exception_details(
    multi_turn_client: AsyncClient,
) -> None:
    """When the service raises, the SSE error event includes the real exception details.

    We can't easily inject a failing service through the existing fixture,
    so we build a one-off app with a failing stub.
    """

    class FailingStub:
        async def run_turn(self, request, *, event_sink=None):
            raise ModelInvocationError("DeepSeek returned an invalid JSON response")

    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_conversation_agent_service] = lambda: FailingStub()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/agent-chat/turn/stream",
            json={
                "conversation_id": "conv-err-001",
                "message": "分析低空冲突",
                "history": [],
                "analysis_summary": None,
            },
        )

    assert response.status_code == 200  # SSE stream always returns 200
    events = parse_sse_events(response.text)
    event_names = [name for name, _ in events]

    assert "complete" not in event_names, "Failing service should not emit complete"
    assert "error" in event_names, f"Expected error event, got: {event_names}"

    error_data = next(data for name, data in events if name == "error")
    assert error_data["code"] == "AGENT_STREAM_FAILED"
    assert "error_type" in error_data, "Error event should include error_type"
    assert "detail" in error_data, "Error event should include detail"
    assert "ModelInvocationError" in error_data["error_type"] or "invalid" in error_data.get("detail", "").lower()


# ---------------------------------------------------------------------------
# Tests: _extract_json_from_llm_response robustness
# ---------------------------------------------------------------------------


class TestExtractJsonFromLLMResponse:
    """Unit tests for the JSON extraction helper that handles common LLM patterns."""

    def test_pure_json(self) -> None:
        result = _extract_json_from_llm_response(
            '{"action": "analyze", "requirements": ["req1", "req2"], "execution_summary": "test"}'
        )
        assert result["action"] == "analyze"
        # F2.9.2: requirements is no longer a recognized field — stripped
        assert "requirements" not in result

    def test_markdown_fenced_json(self) -> None:
        result = _extract_json_from_llm_response(
            '```json\n{"action": "reanalyze", "requirements": ["r1"], "execution_summary": "re"}\n```'
        )
        assert result["action"] == "reanalyze"
        # F2.9.2: requirements is no longer a recognized field — stripped
        assert "requirements" not in result

    def test_markdown_fenced_without_lang(self) -> None:
        result = _extract_json_from_llm_response(
            '```\n{"action": "answer", "answer": "Hello"}\n```'
        )
        assert result["action"] == "answer"
        assert result["answer"] == "Hello"

    def test_json_with_extra_fields_stripped(self) -> None:
        """LLMs often inject fields like 'thinking', 'notes', 'confidence'."""
        result = _extract_json_from_llm_response(
            '{"action": "analyze", "requirements": ["r1"], "execution_summary": "s", "thinking": "x", "notes": "y"}'
        )
        assert result["action"] == "analyze"
        assert "thinking" not in result
        assert "notes" not in result
        # F2.9.2: requirements is no longer a recognized field — stripped
        assert "requirements" not in result
        assert "execution_summary" in result

    def test_json_buried_in_text(self) -> None:
        result = _extract_json_from_llm_response(
            'Based on the analysis, here is the decision:\n{"action": "search_policy", "query": "低空政策", "execution_summary": "查询政策"}'
        )
        assert result["action"] == "search_policy"
        assert result["query"] == "低空政策"

    def test_empty_response_raises(self) -> None:
        with pytest.raises(ValueError, match="Empty"):
            _extract_json_from_llm_response("")

    def test_non_json_response_raises(self) -> None:
        with pytest.raises(ValueError, match="Could not extract JSON"):
            _extract_json_from_llm_response("This is just a plain text response, no JSON here at all.")


# ---------------------------------------------------------------------------
# Tests: deterministic planner multi-turn behavior
# ---------------------------------------------------------------------------


class TestDeterministicPlannerMultiTurn:
    """Verify the deterministic planner correctly transitions analyze → reanalyze."""

    def test_first_turn_empty_history_is_analyze(self) -> None:
        from app.agents.conversation_planner import DeterministicConversationPlanner
        import asyncio

        planner = DeterministicConversationPlanner()
        request = AgentChatTurnRequest(
            conversation_id="test-1",
            message="分析济南低空冲突",
            history=[],
            analysis_summary=None,
        )
        decision = asyncio.run(planner.decide(request))
        assert decision.action == "analyze"

    def test_second_turn_with_adjust_keyword_is_reanalyze(self) -> None:
        from app.agents.conversation_planner import DeterministicConversationPlanner
        import asyncio

        planner = DeterministicConversationPlanner()
        request = AgentChatTurnRequest(
            conversation_id="test-1",
            message="调整巡检时间到下午14:00",
            history=[
                {"role": "user", "content": "分析济南低空冲突方案"},
                {"role": "assistant", "content": "分析完成。"},
            ],
            analysis_summary="当前分析状态：completed。",
        )
        decision = asyncio.run(planner.decide(request))
        assert decision.action == "reanalyze", f"Expected reanalyze, got {decision.action}"
        # F2.9: the planner is no longer responsible for the requirement set;
        # the RequirementResolver reconstructs it from ConversationState + delta.
        assert decision.execution_summary is not None

    def test_second_turn_policy_question_is_search_policy(self) -> None:
        from app.agents.conversation_planner import DeterministicConversationPlanner
        import asyncio

        planner = DeterministicConversationPlanner()
        request = AgentChatTurnRequest(
            conversation_id="test-1",
            message="有什么政策法规依据？",
            history=[
                {"role": "user", "content": "分析济南低空冲突"},
                {"role": "assistant", "content": "分析完成。"},
            ],
            analysis_summary="当前分析状态：completed。",
        )
        decision = asyncio.run(planner.decide(request))
        assert decision.action == "search_policy"

    def test_second_turn_general_question_is_answer(self) -> None:
        from app.agents.conversation_planner import DeterministicConversationPlanner
        import asyncio

        planner = DeterministicConversationPlanner()
        request = AgentChatTurnRequest(
            conversation_id="test-1",
            message="这个分析结果的置信度如何？",
            history=[
                {"role": "user", "content": "分析济南低空冲突"},
                {"role": "assistant", "content": "分析完成。"},
            ],
            analysis_summary="当前分析状态：completed。",
        )
        decision = asyncio.run(planner.decide(request))
        assert decision.action == "answer"
