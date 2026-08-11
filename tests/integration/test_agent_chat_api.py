from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_conversation_agent_service
from app.config import Settings
from app.main import create_app
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse, AgentEvent


class StubConversationAgent:
    async def run_turn(self, request: AgentChatTurnRequest) -> AgentChatTurnResponse:
        return AgentChatTurnResponse(
            conversation_id=request.conversation_id,
            action="answer",
            answer="我会结合当前会话和可用工具继续回答。",
            events=[AgentEvent(kind="answer", label="形成答复", status="completed")],
        )


@pytest.fixture
async def agent_chat_client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_conversation_agent_service] = lambda: StubConversationAgent()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_agent_chat_turn_exposes_a_multi_turn_contract(
    agent_chat_client: AsyncClient,
) -> None:
    response = await agent_chat_client.post(
        "/api/agent-chat/turn",
        json={
            "conversation_id": "conv-ui-1",
            "message": "如果只保留起降点评估，风险会降低吗？",
            "history": [
                {"role": "user", "content": "分析济南起步区无人机物流方案"},
                {"role": "assistant", "content": "已完成风险分析"},
            ],
            "analysis_summary": "当前有 2 项风险、3 条政策证据。",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["conversation_id"] == "conv-ui-1"
    assert body["action"] == "answer"
    assert body["events"][0]["kind"] == "answer"
    assert "继续回答" in body["answer"]


@pytest.mark.asyncio
async def test_agent_chat_turn_rejects_unknown_fields(agent_chat_client: AsyncClient) -> None:
    response = await agent_chat_client.post(
        "/api/agent-chat/turn",
        json={
            "conversation_id": "conv-ui-1",
            "message": "继续分析",
            "force_tool": "search_web",
        },
    )

    assert response.status_code == 422
