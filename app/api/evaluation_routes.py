from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_evaluation_service
from app.evaluation.service import EvaluationService
from app.exceptions import ApiError
from app.schemas.evaluation import EvaluationReport

router = APIRouter(prefix="/api/evaluations", tags=["evaluations"])


@router.post("/run", response_model=EvaluationReport, status_code=status.HTTP_201_CREATED)
async def run_evaluation(
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationReport:
    return await service.run()


@router.get("/summary", response_model=EvaluationReport)
async def get_evaluation_summary(
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationReport:
    try:
        return await service.latest()
    except FileNotFoundError as exc:
        raise ApiError(
            status_code=404,
            code="EVALUATION_NOT_RUN",
            message="No evaluation report has been generated",
        ) from exc


@router.get("/runs/{run_id}", response_model=EvaluationReport)
async def get_evaluation_run(
    run_id: UUID,
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationReport:
    report = await service.get(run_id)
    if report is None:
        raise ApiError(
            status_code=404,
            code="EVALUATION_RUN_NOT_FOUND",
            message="Evaluation run not found",
        )
    return report
