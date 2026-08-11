from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_conversation_agent_service
from app.config import Settings
from app.main import create_app
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse, AgentEvent


class StreamingStubConversationAgent:
    async def run_turn(
        self,
        request: AgentChatTurnRequest,
        *,
        event_sink=None,
    ) -> AgentChatTurnResponse:
        event = AgentEvent(kind="planning", label="判断任务意图", status="completed")
        if event_sink is not None:
            await event_sink(event)
        return AgentChatTurnResponse(
            conversation_id=request.conversation_id,
            action="answer",
            answer="已形成答复。",
            events=[event, AgentEvent(kind="answer", label="形成答复", status="completed")],
        )


@pytest.fixture
async def agent_chat_stream_client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_conversation_agent_service] = lambda: (
        StreamingStubConversationAgent()
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_agent_chat_stream_emits_auditable_events_then_the_final_response(
    agent_chat_stream_client: AsyncClient,
) -> None:
    response = await agent_chat_stream_client.post(
        "/api/agent-chat/turn/stream",
        json={"conversation_id": "stream-ui-1", "message": "分析低空物流任务"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: agent_event" in response.text
    assert '"label": "判断任务意图"' in response.text
    assert "event: complete" in response.text
    assert '"answer": "已形成答复。"' in response.text
