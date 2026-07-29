from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import (
    get_hybrid_conflict_analysis_service,
    get_requirement_relation_service,
)
from app.schemas.hybrid_api import (
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
)
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.requirement_relation_service import RequirementRelationService

router = APIRouter(prefix="/api/requirement-relations", tags=["requirement-relations"])


@router.post(
    "/analyze",
    response_model=ConflictAnalysisResponse,
    status_code=status.HTTP_200_OK,
)
async def analyze_requirement_relations(
    payload: ConflictAnalysisRequest,
    service: Annotated[RequirementRelationService, Depends(get_requirement_relation_service)],
) -> ConflictAnalysisResponse:
    return await service.analyze(payload)


@router.post(
    "/analyze-hybrid",
    response_model=HybridConflictAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="混合冲突分析（规则引擎 + 受限语义体）",
    description=(
        "对一组需求执行确定性规则分析，并可选地叠加受限语义冲突分析。"
        "本接口只输出**辅助分析结论**，不构成任何形式的审批、许可或合规认定；"
        "所有语义结论均需人工确认。"
        "语义分析默认关闭；调用真实（付费）模型需要服务端显式授权，"
        "未授权时返回稳定配置错误而非静默降级。"
        "预算耗尽、语义弃权等属于业务降级状态（HTTP 200，"
        "由 `final_status` 表达），仅请求/资源类错误映射为 4xx。"
        "`error_code` 只在 `final_status=failed` 时出现。"
        "接口幂等：不落库、不修改任何需求。"
    ),
    responses={
        400: {"description": "需求标识无效或数量不满足要求（稳定错误码）"},
        403: {"description": "实时语义分析未获服务端授权"},
        404: {"description": "部分需求不存在"},
        422: {"description": "请求体校验失败（空白/重复标识、越界预算、未知字段）"},
    },
)
async def analyze_hybrid_conflicts(
    payload: HybridConflictAnalysisRequest,
    service: Annotated[
        HybridConflictAnalysisService, Depends(get_hybrid_conflict_analysis_service)
    ],
) -> HybridConflictAnalysisResponse:
    return await service.analyze(payload)
