from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class LLMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1, max_length=64)
    system_prompt: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    content: str
    model_name: str
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    prompt_cache_hit_tokens: int | None = Field(default=None, ge=0)
    prompt_cache_miss_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)


class ModelInvocationError(RuntimeError):
    def __init__(self, message: str = "Model invocation failed") -> None:
        self.code = "MODEL_INVOCATION_FAILED"
        super().__init__(message)


class LLMClient(Protocol):
    async def generate(self, request: LLMRequest) -> LLMResponse: ...
