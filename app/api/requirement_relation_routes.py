from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_requirement_relation_service
from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
)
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
