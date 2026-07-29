from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.retrieval.embedding import TOKEN_PATTERN


class RerankScore(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int = Field(ge=0)
    score: float = Field(ge=0.0, le=1.0)


class RerankerError(RuntimeError):
    def __init__(self, message: str = "Reranker failed") -> None:
        self.code = "RERANKER_FAILED"
        super().__init__(message)


class Reranker(Protocol):
    model_name: str

    async def rerank(
        self,
        query: str,
        documents: Sequence[str],
        *,
        top_n: int,
    ) -> list[RerankScore]: ...


class DeterministicLexicalReranker:
    """Offline reranker used only to exercise and compare the rerank path."""

    model_name = "deterministic-lexical-reranker-v1"

    async def rerank(
        self,
        query: str,
        documents: Sequence[str],
        *,
        top_n: int,
    ) -> list[RerankScore]:
        query_tokens = set(TOKEN_PATTERN.findall(query.casefold()))
        scores: list[RerankScore] = []
        for index, document in enumerate(documents):
            document_tokens = set(TOKEN_PATTERN.findall(document.casefold()))
            score = len(query_tokens & document_tokens) / len(query_tokens) if query_tokens else 0.0
            scores.append(RerankScore(index=index, score=score))
        scores.sort(key=lambda item: (-item.score, item.index))
        return scores[:top_n]


class OpenAICompatibleReranker:
    def __init__(
        self,
        *,
        api_base: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._endpoint = f"{api_base.rstrip('/')}/rerank"
        self._api_key = api_key
        self.model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._http_client = http_client

    async def rerank(
        self,
        query: str,
        documents: Sequence[str],
        *,
        top_n: int,
    ) -> list[RerankScore]:
        if not documents:
            return []
        response = await self._post(
            {
                "model": self.model_name,
                "query": query,
                "documents": list(documents),
                "top_n": min(top_n, len(documents)),
                "return_documents": False,
            }
        )
        try:
            raw_results = response.json()["results"]
            results = [
                RerankScore(index=int(item["index"]), score=float(item["relevance_score"]))
                for item in raw_results
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise RerankerError("Reranker returned an invalid envelope") from exc
        indices = [item.index for item in results]
        expected_count = min(top_n, len(documents))
        if (
            len(indices) != expected_count
            or len(indices) != len(set(indices))
            or any(index >= len(documents) for index in indices)
        ):
            raise RerankerError("Reranker returned an invalid candidate index")
        if any(not math.isfinite(item.score) for item in results):
            raise RerankerError("Reranker returned a non-finite score")
        return results

    async def _post(self, payload: dict[str, object]) -> httpx.Response:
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
                    raise RerankerError("Reranker provider request failed") from exc
                await asyncio.sleep(0.2 * (2**attempt))
        raise RerankerError("Reranker provider request failed")
