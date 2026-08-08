"""Tool: ``search_web`` (P2-6B) — runtime search over public ``.gov.cn`` sources.

Complement to ``search_policy_evidence``: the offline corpus answers "what do
our locked snapshots say", while ``search_web`` answers "what does the live
public web currently say". The semantic agent chooses between them; the web
search tool itself only ever returns verified ``.gov.cn`` content that was
fetched (or served from a sha256-verified cache) — it never fabricates results
and never returns a page the SSRF guards rejected.

Mirrors :class:`SearchPolicyEvidenceTool`: strict args schema, real execution,
a truthful redacted :class:`ToolExecutionRecord`.
"""

from __future__ import annotations

from app.schemas.web_search import WebSearchArgs, WebSearchOutput
from app.services.web_search_service import WebSearchServiceProtocol
from app.tools import BaseTool


class WebSearchTool(BaseTool[WebSearchArgs, WebSearchOutput]):
    name = "search_web"
    description = (
        "在公开的 .gov.cn 政府网站实时搜索低空经济、无人机管理、空域管理等相关政策与法规信息，"
        "用于补充离线政策语料库中没有的最新或未索引内容。"
        "仅返回经过来源校验的政府网站内容；没有结果时如实返回空，绝不编造。"
    )
    args_schema = WebSearchArgs

    def __init__(
        self,
        service: WebSearchServiceProtocol,
        *,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._service = service

    async def execute(self, args: WebSearchArgs) -> WebSearchOutput:
        return await self._service.search(args)

    def _input_summary(self, args: WebSearchArgs) -> str:
        scoped = f", jurisdiction={args.jurisdiction_id}" if args.jurisdiction_id else ""
        return f"web search query={args.query[:80]}{scoped}, top_k={args.top_k}"

    def _output_summary(self, args: WebSearchArgs, output: WebSearchOutput) -> str:
        return f"{output.total_found} web hit(s); status={output.status}"
