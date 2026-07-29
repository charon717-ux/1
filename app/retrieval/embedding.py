from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Protocol

TOKEN_PATTERN = re.compile(r"[\u3400-\u9fff]|[a-z0-9]+", re.IGNORECASE)


class EmbeddingProvider(Protocol):
    dimensions: int
    model_name: str
    profile_name: str

    async def embed(self, text: str) -> list[float]: ...

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...


class EmbeddingProviderError(RuntimeError):
    def __init__(self, message: str = "Embedding provider failed") -> None:
        self.code = "EMBEDDING_PROVIDER_FAILED"
        super().__init__(message)


class DeterministicHashEmbeddingProvider:
    """Offline feature hashing baseline; it does not represent a real model."""

    def __init__(
        self,
        *,
        dimensions: int = 16,
        model_name: str = "fake-hash-embedding-v1",
    ) -> None:
        if dimensions < 4:
            raise ValueError("dimensions must be at least 4")
        self.dimensions = dimensions
        self.model_name = model_name
        self.profile_name = "legacy_hash_v1"

    async def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = TOKEN_PATTERN.findall(text.casefold())
        if not tokens:
            vector[0] = 1.0
            return vector
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    async def embed_query(self, text: str) -> list[float]:
        return await self.embed(text)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [await self.embed(text) for text in texts]
