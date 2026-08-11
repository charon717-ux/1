from __future__ import annotations

import asyncio
import json
import logging
import traceback
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_conversation_agent_service
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse
from app.services.conversation_agent import ConversationAgentService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agent-chat", tags=["agent-chat"])


@router.post(
    "/turn",
    response_model=AgentChatTurnResponse,
    summary="执行一轮可持续追问的低空需求 Agent 对话",
    description=(
        "结合会话历史与已有分析摘要，自主选择受控动作：需求分析、重新分析、"
        "政策 RAG、公开政府网站搜索、直接回答或澄清追问。返回可审计执行事件，"
        "不返回模型私有思维链。"
    ),
)
async def run_agent_chat_turn(
    payload: AgentChatTurnRequest,
    service: Annotated[ConversationAgentService, Depends(get_conversation_agent_service)],
) -> AgentChatTurnResponse:
    return await service.run_turn(payload)


@router.post(
    "/turn/stream",
    summary="以可审计事件流执行一轮低空需求 Agent 对话",
)
async def stream_agent_chat_turn(
    payload: AgentChatTurnRequest,
    service: Annotated[ConversationAgentService, Depends(get_conversation_agent_service)],
) -> StreamingResponse:
    queue: asyncio.Queue[tuple[str, dict[str, object]] | None] = asyncio.Queue()

    async def event_sink(event) -> None:  # type: ignore[no-untyped-def]
        await queue.put(("agent_event", event.model_dump(mode="json")))

    async def execute() -> None:
        try:
            result = await service.run_turn(payload, event_sink=event_sink)
            await queue.put(("complete", result.model_dump(mode="json")))
        except Exception as exc:
            import sys
            exc_type, exc_value, exc_tb = sys.exc_info()
            tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)

            # Find first app/ frame in the traceback
            first_app_frame = ""
            for line in tb_lines:
                stripped = line.strip()
                if stripped and "/app/" in stripped.replace("\\", "/"):
                    first_app_frame = stripped
                    break

            logger.error(
                "[SSE_STREAM_FAILED] conversation_id=%r\n"
                "  stage: at or before SSE emit\n"
                "  exception_type: %s\n"
                "  exception_message: %s\n"
                "  first_app_frame: %s",
                payload.conversation_id,
                type(exc).__name__,
                str(exc)[:500],
                first_app_frame or (tb_lines[-1].strip() if tb_lines else "unknown"),
            )
            logger.debug(
                "[SSE_STREAM_FAILED] Full traceback for conversation_id=%r:\n%s",
                payload.conversation_id,
                "".join(tb_lines),
            )
            await queue.put(
                (
                    "error",
                    {
                        "code": "AGENT_STREAM_FAILED",
                        "message": "Agent 执行未完成，请稍后重试。",
                        "error_type": type(exc).__name__,
                        "detail": _safe_error_detail(exc),
                    },
                )
            )
        finally:
            await queue.put(None)

    async def event_stream() -> AsyncIterator[str]:
        task = asyncio.create_task(execute())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _safe_error_detail(exc: Exception) -> str:
    """Return a safe, non-leaking error detail string for SSE error events."""
    detail = str(exc) or type(exc).__name__
    # Truncate to avoid leaking long stack traces or prompts into the client.
    return detail[:500]
