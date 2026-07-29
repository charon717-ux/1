from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from typing import Any

import httpx

from app.retrieval.embedding import EmbeddingProviderError


class OpenAICompatibleEmbeddingProvider:
    profile_name = "semantic_v2"

    def __init__(
        self,
        *,
        api_base: str,
        api_key: str,
        model_name: str,
        dimensions: int,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        batch_size: int = 32,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._endpoint = f"{api_base.rstrip('/')}/embeddings"
        self._api_key = api_key
        self.model_name = model_name
        self.dimensions = dimensions
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._batch_size = batch_size
        self._http_client = http_client

    async def embed(self, text: str) -> list[float]:
        return await self.embed_query(text)

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        results: list[list[float]] = []
        for offset in range(0, len(texts), self._batch_size):
            results.extend(await self._embed_batch(list(texts[offset : offset + self._batch_size])))
        return results

    async def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        response = await self._post({"model": self.model_name, "input": texts})
        try:
            data = response.json()["data"]
            ordered = sorted(data, key=lambda item: int(item["index"]))
            indices = [int(item["index"]) for item in ordered]
            if len(ordered) != len(texts) or indices != list(range(len(texts))):
                raise ValueError("embedding result count mismatch")
            vectors = [[float(value) for value in item["embedding"]] for item in ordered]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingProviderError("Embedding provider returned an invalid envelope") from exc
        for vector in vectors:
            if len(vector) != self.dimensions:
                raise EmbeddingProviderError(
                    "Embedding dimension does not match configured profile"
                )
            if any(not math.isfinite(value) for value in vector):
                raise EmbeddingProviderError("Embedding contains a non-finite value")
        return vectors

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
                    raise EmbeddingProviderError("Embedding provider request failed") from exc
                await asyncio.sleep(0.2 * (2**attempt))
        raise EmbeddingProviderError("Embedding provider request failed")
