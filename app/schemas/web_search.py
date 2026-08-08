"""API-boundary schemas for the P2-6B runtime web search tool.

The tool searches public ``.gov.cn`` sources at runtime (live web), complementing
the offline policy-evidence corpus. Everything here is intentionally minimal and
scoped:

* ``WebSearchArgs`` — the tool's argument schema (strict, no extra fields);
* ``WebSearchResult`` — a single verified, cacheable hit (title/url/snippet +
  a content hash so later sessions can reuse the snapshot without re-fetching);
* ``WebSearchOutput`` — the tool's output (never fabricated; an empty result set
  with ``status="none"`` is a truthful answer, not an error).
"""

from __future__ import annotations

from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from app.schemas.requirement_analysis import AnalysisModel

WEB_SEARCH_MAX_QUERY_CHARS = 500
WEB_SEARCH_MAX_RESULTS = 10


class WebSearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=WEB_SEARCH_MAX_QUERY_CHARS)
    # Optional narrowing: prefer results for this jurisdiction when given.
    jurisdiction_id: str | None = Field(default=None, min_length=1, max_length=128)
    top_k: int = Field(default=5, ge=1, le=WEB_SEARCH_MAX_RESULTS)


class WebSearchResult(AnalysisModel):
    title: str = Field(min_length=1, max_length=400)
    url: AnyHttpUrl
    snippet: str = Field(default="", max_length=2000)
    # sha256 of the sanitized extracted text — used as the cache key so repeat
    # queries return the same verified snapshot without a live fetch.
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_host: str = Field(min_length=1, max_length=253)


class WebSearchOutput(AnalysisModel):
    query: str = Field(min_length=1, max_length=WEB_SEARCH_MAX_QUERY_CHARS)
    results: list[WebSearchResult] = Field(default_factory=list, max_length=WEB_SEARCH_MAX_RESULTS)
    total_found: int = Field(default=0, ge=0)
    status: Literal["found", "insufficient", "none", "error"] = "none"
    error_code: str | None = Field(default=None, max_length=64)
    retrieved_from_cache: bool = False
