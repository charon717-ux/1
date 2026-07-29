from __future__ import annotations

from collections.abc import Mapping, Set

from app.llm.base import LLMRequest, LLMResponse, ModelInvocationError


class FakeLLMClient:
    """Deterministic, network-free model adapter for tests and demos."""

    def __init__(
        self,
        *,
        response_map: Mapping[str, str] | None = None,
        default_response: str = "{}",
        fail_on_prompts: Set[str] | None = None,
    ) -> None:
        self._response_map = dict(response_map or {})
        self._default_response = default_response
        self._fail_on_prompts = set(fail_on_prompts or set())

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if request.prompt in self._fail_on_prompts:
            raise ModelInvocationError("Fake model invocation failed")

        content = self._response_map.get(request.prompt, self._default_response)
        return LLMResponse(
            content=content,
            model_name="fake-deterministic-v1",
            prompt_tokens=_token_estimate(request.prompt),
            completion_tokens=_token_estimate(content),
        )


def _token_estimate(text: str) -> int:
    return max(1, len(text.split())) if text else 0
