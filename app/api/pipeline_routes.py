from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_requirement_pipeline_service
from app.schemas.pipeline import (
    RequirementPipelineRequest,
    RequirementPipelineResponse,
)
from app.services.requirement_pipeline_service import RequirementPipelineService

router = APIRouter(prefix="/api/pipeline", tags=["requirement-pipeline"])


@router.post(
    "/run",
    response_model=RequirementPipelineResponse,
    status_code=status.HTTP_200_OK,
    summary="一条龙：自然语言需求 → 结构化抽取 → 混合冲突分析 → 政策证据",
    description=(
        "接受 1–5 条自然语言需求，逐条单轮抽取为结构化需求草稿，自动标记缺省并确认后，"
        "执行混合冲突分析（政策证据在两条及以上需求时检索）。只输出辅助分析结论，"
        "不构成审批 / 许可 / 合规认定；所有语义结论均需人工确认。单条需求诚实降级为"
        "完整性检查。该端点会创建访谈会话并写入需求仓库，供后续报告导出复用。"
    ),
    responses={
        403: {"description": "实时语义分析未获服务端授权"},
        404: {"description": "抽取出的需求草稿不存在"},
        409: {"description": "访谈会话已处于完成态，无法重复收尾"},
        422: {
            "description": (
                "请求体校验失败（空白/超长需求文本、超过 5 条、未知字段、内容被安全网关拒绝）"
            )
        },
        503: {
            "description": "真实模型 Provider 未正确配置（无法执行实时语义分析）",
        },
    },
)
async def run_requirement_pipeline(
    payload: RequirementPipelineRequest,
    service: Annotated[RequirementPipelineService, Depends(get_requirement_pipeline_service)],
) -> RequirementPipelineResponse:
    return await service.run(payload)
