from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.dependencies import get_readiness_probe
from app.config import Settings
from app.schemas.api import (
    HealthResponse,
    ProviderComponentStatus,
    ProviderStatusResponse,
    ReadinessResponse,
)
from app.services.readiness import ReadinessProbe

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    return HealthResponse(service=settings.app_name, version=settings.app_version)


@router.get("/api/providers/status", response_model=ProviderStatusResponse, tags=["system"])
async def provider_status(request: Request) -> ProviderStatusResponse:
    settings: Settings = request.app.state.settings
    real_mode = any(
        (
            settings.llm_provider != "fake",
            settings.embedding_provider != "fake",
            settings.reranker_provider != "none",
        )
    )
    return ProviderStatusResponse(
        runtime_mode="real" if real_mode else "offline",
        llm=ProviderComponentStatus(
            provider=settings.llm_provider,
            model=settings.llm_model,
            configured=settings.llm_provider == "fake"
            or bool(settings.llm_api_base and settings.llm_api_key),
        ),
        embedding=ProviderComponentStatus(
            provider=settings.embedding_provider,
            model=settings.embedding_model,
            configured=settings.embedding_provider == "fake"
            or bool(settings.embedding_api_base and settings.embedding_api_key),
            dimensions=settings.embedding_dimensions,
            profile=(
                "semantic_v2"
                if settings.embedding_provider == "openai_compatible"
                else "legacy_hash_v1"
            ),
        ),
        reranker=ProviderComponentStatus(
            provider=settings.reranker_provider,
            model=settings.reranker_model,
            configured=settings.reranker_provider == "none"
            or bool(
                settings.reranker_api_base and settings.reranker_api_key and settings.reranker_model
            ),
        ),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
    tags=["system"],
)
async def ready(
    response: Response,
    probe: Annotated[ReadinessProbe, Depends(get_readiness_probe)],
) -> ReadinessResponse:
    result = await probe.check()
    if not result.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="not_ready", checks=result.checks)
    return ReadinessResponse(status="ready", checks=result.checks)
