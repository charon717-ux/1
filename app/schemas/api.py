from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(ApiModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class ReadinessResponse(ApiModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, str]


class ProviderComponentStatus(ApiModel):
    provider: str
    model: str | None = None
    configured: bool
    dimensions: int | None = None
    profile: str | None = None


class ProviderStatusResponse(ApiModel):
    runtime_mode: Literal["offline", "real"]
    llm: ProviderComponentStatus
    embedding: ProviderComponentStatus
    reranker: ProviderComponentStatus


class ErrorDetail(ApiModel):
    code: str
    message: str
    request_id: str | None = None


class ErrorResponse(ApiModel):
    error: ErrorDetail
