"""Delivery export API endpoints.

``GET /api/conversations/{conversation_id}/export/{format}``

Reads the persisted ``ConversationState``, builds ``DeliveryExportData``,
and returns a Word (.docx) or Excel (.xlsx) file for download.

Zero model calls — works even when the model provider is unavailable.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.repositories.conversation_state import ConversationStateRepository
from app.schemas.conversation_state import ConversationState
from app.services.conversation_state_store import ConversationStateStore
from app.services.delivery_export_builder import DeliveryExportBuilder
from app.services.delivery_export_excel import render_delivery_xlsx
from app.services.delivery_export_word import render_delivery_docx

router = APIRouter(prefix="/api/conversations", tags=["export"])


def get_state_store(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConversationStateStore:
    return ConversationStateStore(ConversationStateRepository(session))


async def _load_state(
    conversation_id: str, store: ConversationStateStore
) -> ConversationState:
    """Load persisted state or raise 404."""
    state = await store.load(conversation_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"未找到会话 {conversation_id} 的分析状态。请先完成至少一轮分析。",
        )
    if not state.requirements:
        raise HTTPException(
            status_code=400,
            detail="当前会话尚未提取到任务需求，无法生成导出报告。",
        )
    if state.last_analysis_snapshot is None:
        raise HTTPException(
            status_code=400,
            detail="当前会话尚未完成冲突分析，无法生成导出报告。请先执行分析。",
        )
    return state


@router.get("/{conversation_id}/export/word", response_class=Response)
async def export_word(
    conversation_id: str,
    store: Annotated[ConversationStateStore, Depends(get_state_store)],
) -> Response:
    """Generate a Word (.docx) competition delivery report."""
    state = await _load_state(conversation_id, store)

    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_docx(data)

    now = datetime.now()
    stem = f"济南市低空跨部门任务协同分析报告_{now.strftime('%Y%m%d_%H%M')}"
    filename = f"{stem}.docx"

    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": disposition,
            "X-Export-LLM-Calls": "0",
        },
    )


@router.get("/{conversation_id}/export/excel", response_class=Response)
async def export_excel(
    conversation_id: str,
    store: Annotated[ConversationStateStore, Depends(get_state_store)],
) -> Response:
    """Generate an Excel (.xlsx) competition delivery workbook."""
    state = await _load_state(conversation_id, store)

    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)

    now = datetime.now()
    stem = f"济南市低空跨部门任务协同分析报告_{now.strftime('%Y%m%d_%H%M')}"
    filename = f"{stem}.xlsx"

    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": disposition,
            "X-Export-LLM-Calls": "0",
        },
    )
