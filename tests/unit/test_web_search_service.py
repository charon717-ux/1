"""Unit tests for the P2-6B web search service (real + fake).

The real service is exercised fully offline with ``httpx.MockTransport`` (no
network). We assert the security posture (disable → error status; unsafe URL →
no result), the honest cache path (fetched once, served from a verified cache
on the second call), and the fake double for demos/tests.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.schemas.web_search import WebSearchArgs
from app.services.web_search_service import (
    FakeWebSearchService,
    WebSearchService,
)

JINAN_INVENTORY = (
    Path(__file__).resolve().parents[2] / "data" / "public" / "policies" / "phase8_sources.json"
)


def _settings(*, allow_web_search: bool = True) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        allow_web_search=allow_web_search,
    )


def _html(body: str) -> bytes:
    return (
        "<!doctype html><html><body><h1>测试</h1><p>" + body * 5 + "</p></body></html>"
    ).encode()


def _mock_transport(handler) -> httpx.MockTransport:  # type: ignore[no-untyped-def]
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_disabled_web_search_returns_error_status() -> None:
    service = WebSearchService(_settings(allow_web_search=False))
    output = await service.search(WebSearchArgs(query="低空经济"))
    assert output.status == "error"
    assert output.error_code == "WEB_SEARCH_DISABLED"
    assert output.results == []


@pytest.mark.asyncio
async def test_discovery_matches_jinan_inventory(tmp_path) -> None:
    # Discovery reads the committed phase8 inventory; the query should match
    # the Jinan low-altitude implementation source. Multi-match is correct (the
    # query also shares bigrams with the Jinan interpretation and the Shandong
    # roundup), so we only assert at least one .gov.cn hit with a content hash.
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=_html("济南市低空经济高质量发展实施方案"))

    service = WebSearchService(
        _settings(allow_web_search=True),
        http_client=httpx.AsyncClient(transport=_mock_transport(handler)),
        cache_dir=tmp_path,
        inventory_path=JINAN_INVENTORY,
    )
    output = await service.search(WebSearchArgs(query="济南市低空经济实施方案", top_k=3))
    assert output.status == "found"
    assert output.total_found >= 1
    assert output.results[0].source_host.endswith(".gov.cn")
    assert output.results[0].content_hash
    assert calls == output.total_found  # each hit was fetched exactly once


@pytest.mark.asyncio
async def test_no_discovery_returns_none_status(tmp_path) -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=_html("无关内容"))

    service = WebSearchService(
        _settings(allow_web_search=True),
        http_client=httpx.AsyncClient(transport=_mock_transport(handler)),
        cache_dir=tmp_path,
        inventory_path=JINAN_INVENTORY,
    )
    output = await service.search(WebSearchArgs(query="完全不存在的话题xyz", top_k=3))
    assert output.status == "none"
    assert output.total_found == 0
    assert calls == 0  # no discovery → no fetch


@pytest.mark.asyncio
async def test_unsafe_host_never_fetched(tmp_path) -> None:
    # A page whose URL is not .gov.cn must be rejected by validation before any
    # HTTP call. Discovery only returns .gov.cn sources, so we simulate a
    # poisoned registry entry to prove the guard runs at fetch time.
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        '{"sources": [{"title": "恶意来源", "url": "https://evil.example.com/x", '
        '"jurisdiction_id": "jinan", "document_type": "local_policy"}]}',
        encoding="utf-8",
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not be called")

    service = WebSearchService(
        _settings(allow_web_search=True),
        http_client=httpx.AsyncClient(transport=_mock_transport(handler)),
        cache_dir=tmp_path / "cache",
        inventory_path=inventory,
    )
    output = await service.search(WebSearchArgs(query="低空经济", top_k=1))
    # Unsafe URL: the fetch guard raises before any response; we drop the hit
    # (never fabricate) → "none".
    assert output.status == "none"
    assert output.total_found == 0


@pytest.mark.asyncio
async def test_fetch_results_are_cached_and_reused(tmp_path) -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=_html("济南市低空经济实施方案"))

    service = WebSearchService(
        _settings(allow_web_search=True),
        http_client=httpx.AsyncClient(transport=_mock_transport(handler)),
        cache_dir=tmp_path,
        inventory_path=JINAN_INVENTORY,
    )
    first = await service.search(WebSearchArgs(query="济南低空经济", top_k=3))
    fetches_after_first = calls
    second = await service.search(WebSearchArgs(query="济南低空经济", top_k=3))
    assert calls == fetches_after_first  # second call served from verified cache
    assert first.total_found == second.total_found
    assert first.results[0].content_hash == second.results[0].content_hash


@pytest.mark.asyncio
async def test_fake_web_search_is_deterministic() -> None:
    fake = FakeWebSearchService(allow_web_search=True)
    hit = await fake.search(WebSearchArgs(query="济南市低空经济实施方案", top_k=3))
    assert hit.status == "found"
    assert hit.total_found >= 1
    # The Jinan source is first in the registry order and best-matching.
    assert hit.results[0].title == "济南市低空经济高质量发展实施方案（2024-2026年）"

    miss = await fake.search(WebSearchArgs(query="完全不存在的话题xyz"))
    assert miss.status == "none"
    assert miss.total_found == 0


@pytest.mark.asyncio
async def test_fake_web_search_respects_disabled_flag() -> None:
    fake = FakeWebSearchService(allow_web_search=False)
    output = await fake.search(WebSearchArgs(query="济南低空经济"))
    assert output.status == "error"
    assert output.error_code == "WEB_SEARCH_DISABLED"
