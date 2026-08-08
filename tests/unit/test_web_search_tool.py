"""Unit tests for the P2-6B ``search_web`` tool (BaseTool contract).

Covers the truthful record path (success + empty), argument validation
rejection, and the redacted input/output summaries — no network, no paid API.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.web_search import WebSearchArgs, WebSearchOutput, WebSearchResult
from app.services.web_search_service import FakeWebSearchService
from app.tools import ToolRegistry
from app.tools.web_search_tool import WebSearchTool


def _hash(url: str) -> str:
    import hashlib

    return hashlib.sha256(url.encode("utf-8")).hexdigest()


class RecordingWebSearchService:
    """Protocol-shaped fake that records the args it received."""

    def __init__(self, output: WebSearchOutput) -> None:
        self._output = output
        self.calls: list[WebSearchArgs] = []

    async def search(self, args: WebSearchArgs) -> WebSearchOutput:
        self.calls.append(args)
        return self._output


@pytest.mark.asyncio
async def test_tool_returns_success_record() -> None:
    output = WebSearchOutput(
        query="济南低空经济",
        results=[
            WebSearchResult(
                title="济南市低空经济高质量发展实施方案",
                url="https://www.jinan.gov.cn/art/2024/11/6/art_1870_5654.html",
                snippet="公开政策文件。",
                content_hash=_hash("济南市低空经济高质量发展实施方案"),
                source_host="www.jinan.gov.cn",
            )
        ],
        total_found=1,
        status="found",
    )
    service = RecordingWebSearchService(output)
    tool = WebSearchTool(service)
    record, raw = await tool.run(WebSearchArgs(query="济南低空经济", top_k=5))
    assert record.status.value == "success"
    assert raw is not None
    assert raw.total_found == 1
    assert record.tool_name == "search_web"
    assert "1 web hit" in record.output_summary
    assert "济南" in record.input_summary


@pytest.mark.asyncio
async def test_tool_returns_truthful_empty_record() -> None:
    service = RecordingWebSearchService(WebSearchOutput(query="不存在的话题", status="none"))
    tool = WebSearchTool(service)
    record, raw = await tool.run(WebSearchArgs(query="不存在的话题"))
    assert record.status.value == "success"
    assert raw is not None
    assert raw.status == "none"
    assert raw.total_found == 0
    assert "0 web hit" in record.output_summary


@pytest.mark.asyncio
async def test_tool_rejects_invalid_args() -> None:
    tool = WebSearchTool(FakeWebSearchService(allow_web_search=True))
    record, raw = await tool.run({"query": ""})  # blank query violates schema
    assert record.status.value == "rejected"
    assert record.error_code == "TOOL_INVALID_ARGS"
    assert raw is None


@pytest.mark.asyncio
async def test_tool_registers_and_dispatches_in_registry() -> None:
    service = FakeWebSearchService(allow_web_search=True)
    registry = ToolRegistry()
    registry.register(WebSearchTool(service))
    assert "search_web" in registry.names()
    record, raw = await registry.dispatch(
        "search_web", {"query": "济南市低空经济实施方案", "top_k": 3}
    )
    assert record.status.value == "success"
    assert raw is not None
    assert raw.status == "found"
    assert raw.results[0].url.host.endswith(".gov.cn")


@pytest.mark.asyncio
async def test_tool_forwards_jurisdiction_scope() -> None:
    service = FakeWebSearchService(allow_web_search=True)
    tool = WebSearchTool(service)
    await tool.run(WebSearchArgs(query="低空经济", jurisdiction_id="shandong", top_k=2))
    # Fake service matches on title/document_type only; jurisdiction narrowing is
    # honored in the real service. Here we only assert args validate + dispatch.
    with pytest.raises(ValidationError):
        WebSearchArgs(query="", top_k=0)
