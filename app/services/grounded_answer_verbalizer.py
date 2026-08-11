"""Grounded LLM Verbalizer — F2.8.1.

The verbalizer calls the LLM ONLY for expression — never for analysis or
fact-finding. Its output is validated mechanically before being returned.

Failures (timeout, ModelInvocationError, empty response, validation failure,
or second retry failure) are surfaced as ``VerbalizerError`` so the caller
can fall back to the deterministic renderer. They must NOT escalate to
AGENT_STREAM_FAILED when the pipeline succeeded.
"""

from __future__ import annotations

import logging
from typing import Protocol

from app.llm.base import LLMRequest, LLMResponse, ModelInvocationError
from app.prompts.grounded_answer_v1 import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_answer_prompt,
)
from app.schemas.answer_context import AnswerContext
from app.services.grounding_validator import GroundingValidator

logger = logging.getLogger(__name__)


class VerbalizerError(RuntimeError):
    """Raised when the LLM verbalizer cannot produce a valid grounded answer.

    Callers MUST catch this and fall back to the deterministic renderer.
    It must NEVER escalate to a stream-level failure when the pipeline succeeded.
    """

    def __init__(self, message: str = "Grounded answer verbalization failed") -> None:
        super().__init__(message)


class LLMClientProtocol(Protocol):
    """Subset of LLMClient needed by the verbalizer — simplifies testing."""

    async def generate(self, request: LLMRequest) -> LLMResponse: ...


class GroundedAnswerVerbalizer:
    """Call the LLM to express pipeline results in natural language.

    The verbalizer is stateless after construction. One instance can serve
    the entire application lifetime.
    """

    def __init__(
        self,
        client: LLMClientProtocol,
        *,
        validator: GroundingValidator | None = None,
        temperature: float = 0.25,
        max_tokens: int = 2000,
    ) -> None:
        self._client = client
        self._validator = validator or GroundingValidator()
        self._temperature = temperature
        self._max_tokens = max_tokens

    async def generate(self, context: AnswerContext) -> str:
        """Generate a grounded natural-language answer.

        Returns:
            The validated answer text.

        Raises:
            VerbalizerError: When the LLM cannot produce a valid answer
                (timeout, empty, validation failure after retry).
        """

        # --- First attempt ---
        try:
            answer = await self._call_llm(context)
        except ModelInvocationError as exc:
            raise VerbalizerError(
                "LLM invocation failed on first attempt"
            ) from exc

        if not answer or not answer.strip():
            raise VerbalizerError("LLM returned empty answer")

        # Validate.
        result = self._validator.validate(answer, context)
        if result.passed:
            logger.info(
                "Grounded answer generated successfully (%d chars)",
                len(answer),
            )
            return answer

        # --- Controlled regeneration with corrective instruction ---
        logger.warning(
            "Grounding validation failed: %s. Attempting one controlled regeneration.",
            result.failure_summary,
        )

        try:
            answer = await self._call_llm(
                context,
                corrective_instruction=result.failure_summary,
            )
        except ModelInvocationError as exc:
            raise VerbalizerError(
                "LLM invocation failed on regeneration attempt"
            ) from exc

        if not answer or not answer.strip():
            raise VerbalizerError("LLM returned empty answer on regeneration")

        result2 = self._validator.validate(answer, context)
        if result2.passed:
            logger.info(
                "Grounded answer generated successfully on regeneration (%d chars)",
                len(answer),
            )
            return answer

        # Both attempts failed — fall back to deterministic.
        logger.error(
            "Grounding validation failed on regeneration: %s. Falling back to deterministic.",
            result2.failure_summary,
        )
        raise VerbalizerError(
            f"Grounding validation failed after regeneration: {result2.failure_summary}"
        )

    async def _call_llm(
        self,
        context: AnswerContext,
        *,
        corrective_instruction: str | None = None,
    ) -> str:
        """Make a single LLM call for verbalization."""

        prompt = build_answer_prompt(context)
        if corrective_instruction:
            prompt += (
                "\n\n⚠️ 上一次回答因以下问题被拒绝："
                + corrective_instruction
                + "\n请严格遵守 ANSWER_CONTEXT 的事实边界，重新生成回答。"
            )

        metadata: dict[str, object] = {
            "operation": "grounded_answer_generation",
            "prompt_version": PROMPT_VERSION,
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }

        if corrective_instruction:
            metadata["operation"] = "grounded_answer_generation_retry"
            metadata["previous_failure"] = corrective_instruction

        response = await self._client.generate(
            LLMRequest(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
                prompt_version=PROMPT_VERSION,
                metadata=metadata,
            )
        )

        return self._extract_answer(response.content)

    @staticmethod
    def _extract_answer(content: str) -> str:
        """Extract natural-language answer from the LLM response.

        The LLM may sometimes wrap the answer in JSON; we defensively unwrap.
        """
        import json

        normalized = content.strip()
        if not normalized:
            return ""

        # Try JSON unwrap.
        try:
            payload = json.loads(normalized)
        except json.JSONDecodeError:
            return normalized[:8000]

        if isinstance(payload, dict):
            answer = payload.get("answer")
            if isinstance(answer, str):
                return answer.strip()[:8000]
            # Some models return {"response": "..."} or {"content": "..."}
            for key in ("response", "content", "text", "message"):
                val = payload.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()[:8000]

        return normalized[:8000]
