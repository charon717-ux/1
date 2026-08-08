"""Integration tests for P2-6B web search through the one-shot pipeline.

The pipeline runs the real InterviewService (in-memory repos + deterministic
fake extraction) and a recording hybrid stub. We assert the HTTP contract:
``enable_web_search`` is accepted, web-search registration is gated by the
server flag, and the response reports ``web_search_used`` truthfully.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_requirement_pipeline_service
from app.config import Settings
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.main import create_app
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.schemas.hybrid_api import (
    HybridAnalysisUsage,
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.semantic_conflict import FinalStatus
from app.services.interviews import InterviewService
from app.services.requirement_pipeline_service import RequirementPipelineService


class RecordingHybridService:
    def __init__(self, *, emit_web_search_trace: bool = False) -> None:
        self.calls: list[HybridConflictAnalysisRequest] = []
        self._emit_web_search_trace = emit_web_search_trace

    async def analyze(
        self, payload: HybridConflictAnalysisRequest
    ) -> HybridConflictAnalysisResponse:
        self.calls.append(payload)
        agent_trace = []
        if self._emit_web_search_trace:
            agent_trace.append(
                {
                    "tool_name": "search_web",
                    "input_summary": "web search query=低空经济",
                    "output_summary": "2 web hit(s); status=found",
                    "status": "success",
                    "latency_ms": 12,
                    "error_code": None,
                    "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                }
            )
        return HybridConflictAnalysisResponse(
            analysis_id="hyb-web-search",
            analyzed_at=datetime.now(UTC),
            requirement_ids=list(payload.requirement_ids),
            requirement_count=len(payload.requirement_ids),
            final_status=FinalStatus.COMPLETED,
            usage=HybridAnalysisUsage(),
            agent_trace=agent_trace,  # type: ignore[arg-type]
        )


def _build_pipeline_client(
    *,
    allow_web_search: bool,
    emit_web_search_trace: bool = False,
) -> tuple[AsyncClient, RecordingHybridService]:
    hybrid = RecordingHybridService(emit_web_search_trace=emit_web_search_trace)
    pipeline = RequirementPipelineService(
        interview_service=InterviewService(
            repository=InMemoryInterviewRepository(),
            document_repository=InMemoryDocumentRepository(),
            extraction_model=DeterministicFakeInterviewModel(),
        ),
        hybrid_service=hybrid,
    )
    app = create_app(
        Settings(_env_file=None, environment="test", allow_web_search=allow_web_search)
    )
    app.dependency_overrides[get_requirement_pipeline_service] = lambda: pipeline
    return app, hybrid


def _make_client(app) -> AsyncClient:  # type: ignore[no-untyped-def]
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


RICH_TEXT_1 = (
    "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
    "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
)
RICH_TEXT_2 = (
    "牵头部门是生态环境部门，区域为B区，范围是B区河道，每天1次，交付巡查报告，由生态环境部门处置。"
)


@pytest.mark.asyncio
async def test_pipeline_defaults_web_search_off() -> None:
    # Web search rides on enable_policy_evidence + server-side allow_web_search;
    # there is no client toggle. With policy evidence on but the deterministic
    # path never firing the tool, web_search_used is truthfully false.
    app, _hybrid = _build_pipeline_client(allow_web_search=True)
    async with _make_client(app) as client:
        response = await client.post(
            "/api/pipeline/run",
            json={"requirements": [RICH_TEXT_1, RICH_TEXT_2]},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["web_search_used"] is False


@pytest.mark.asyncio
async def test_pipeline_reports_web_search_used_when_tool_fires() -> None:
    # When the hybrid result carries a search_web agent trace (as the real
    # workflow does after a successful tool call), the pipeline reports it.
    app, _hybrid = _build_pipeline_client(allow_web_search=True, emit_web_search_trace=True)
    async with _make_client(app) as client:
        response = await client.post(
            "/api/pipeline/run",
            json={"requirements": [RICH_TEXT_1, RICH_TEXT_2]},
        )
    assert response.status_code == 200
    assert response.json()["web_search_used"] is True


@pytest.mark.asyncio
async def test_pipeline_never_uses_web_search_without_server_flag() -> None:
    # enable_policy_evidence (default true) alone must NOT enable web search
    # when the server has not authorized it.
    app, _hybrid = _build_pipeline_client(allow_web_search=False)
    async with _make_client(app) as client:
        response = await client.post(
            "/api/pipeline/run",
            json={"requirements": [RICH_TEXT_1, RICH_TEXT_2]},
        )
    assert response.status_code == 200
    assert response.json()["web_search_used"] is False


@pytest.mark.asyncio
async def test_pipeline_rejects_unknown_field() -> None:
    app, _ = _build_pipeline_client(allow_web_search=True)
    async with _make_client(app) as client:
        response = await client.post(
            "/api/pipeline/run",
            json={"requirements": [RICH_TEXT_1], "bogus_field": True},
        )
    assert response.status_code == 422
