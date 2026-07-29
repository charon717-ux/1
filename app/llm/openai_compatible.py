from __future__ import annotations

import asyncio
from typing import Any, Literal

import httpx

from app.llm.base import LLMRequest, LLMResponse, ModelInvocationError


class OpenAICompatibleLLMClient:
    """Minimal Chat Completions adapter with bounded retries and redacted failures."""

    def __init__(
        self,
        *,
        api_base: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        thinking_mode: Literal["provider_default", "enabled", "disabled"] = "provider_default",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._endpoint = f"{api_base.rstrip('/')}/chat/completions"
        self._api_key = api_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._thinking_mode = thinking_mode
        self._http_client = http_client

    async def generate(self, request: LLMRequest) -> LLMResponse:
        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        payload: dict[str, Any] = {"model": self._model_name, "messages": messages}
        if self._thinking_mode != "provider_default":
            payload["thinking"] = {"type": self._thinking_mode}
        for key in ("response_format", "temperature", "max_tokens"):
            if key in request.metadata:
                payload[key] = request.metadata[key]

        response = await self._post(payload)
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            usage = body.get("usage") or {}
            completion_details = usage.get("completion_tokens_details") or {}
            if not isinstance(content, str):
                raise TypeError("message content is not text")
            return LLMResponse(
                content=content,
                model_name=str(body.get("model") or self._model_name),
                prompt_tokens=_optional_int(usage, "prompt_tokens"),
                completion_tokens=_optional_int(usage, "completion_tokens"),
                prompt_cache_hit_tokens=_optional_int(usage, "prompt_cache_hit_tokens"),
                prompt_cache_miss_tokens=_optional_int(usage, "prompt_cache_miss_tokens"),
                reasoning_tokens=_optional_int(completion_details, "reasoning_tokens"),
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelInvocationError("Model returned an invalid response envelope") from exc

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        for attempt in range(self._max_retries + 1):
            try:
                if self._http_client is not None:
                    response = await self._http_client.post(
                        self._endpoint,
                        json=payload,
                        headers=headers,
                        timeout=self._timeout_seconds,
                    )
                else:
                    async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                        response = await client.post(self._endpoint, json=payload, headers=headers)
                response.raise_for_status()
                return response
            except httpx.HTTPError as exc:
                retryable = not isinstance(exc, httpx.HTTPStatusError) or (
                    exc.response.status_code == 429 or exc.response.status_code >= 500
                )
                if attempt >= self._max_retries or not retryable:
                    raise ModelInvocationError("Model provider request failed") from exc
                await asyncio.sleep(0.2 * (2**attempt))
        raise ModelInvocationError("Model provider request failed")


def _optional_int(mapping: dict[str, Any], key: str) -> int | None:
    value = mapping.get(key)
    return None if value is None else int(value)
