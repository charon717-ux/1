"""Integration tests for ``POST /api/pipeline/run`` (P2-6A one-shot pipeline).

The route runs the real InterviewService (in-memory repos + deterministic fake
extraction) and a recording hybrid stub, so the test asserts the HTTP contract
without a database or a paid provider.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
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


class EchoHybridService:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def analyze(
        self, payload: HybridConflictAnalysisRequest
    ) -> HybridConflictAnalysisResponse:
        self.calls.append(list(payload.requirement_ids))
        return HybridConflictAnalysisResponse(
            analysis_id="hyb-pipeline-api",
            analyzed_at=datetime.now(UTC),
            requirement_ids=list(payload.requirement_ids),
            requirement_count=len(payload.requirement_ids),
            final_status=FinalStatus.COMPLETED,
            usage=HybridAnalysisUsage(),
        )


@pytest.fixture
async def pipeline_client() -> AsyncIterator[AsyncClient]:
    interview = InterviewService(
        repository=InMemoryInterviewRepository(),
        document_repository=InMemoryDocumentRepository(),
        extraction_model=DeterministicFakeInterviewModel(),
    )
    hybrid = EchoHybridService()
    pipeline = RequirementPipelineService(
        interview_service=interview,
        hybrid_service=hybrid,
    )
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_requirement_pipeline_service] = lambda: pipeline
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


RICH_TEXT_1 = (
    "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
    "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
)
RICH_TEXT_2 = (
    "牵头部门是生态环境部门，区域为B区，范围是B区河道，每天1次，交付巡查报告，由生态环境部门处置。"
)


@pytest.mark.asyncio
async def test_pipeline_api_returns_sessions_and_analysis(pipeline_client: AsyncClient) -> None:
    response = await pipeline_client.post(
        "/api/pipeline/run",
        json={
            "requirements": [RICH_TEXT_1, RICH_TEXT_2],
            "enable_policy_evidence": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["pipeline_id"].startswith("pip-")
    assert body["requirements"] == [RICH_TEXT_1, RICH_TEXT_2]
    assert len(body["sessions"]) == 2
    assert all(session["status"] == "completed" for session in body["sessions"])
    assert all(
        session["draft"]["processing_status"] == "ready_for_analysis"
        for session in body["sessions"]
    )
    assert len(body["draft_ids"]) == 2
    assert body["analysis"]["final_status"] == "completed"
    assert body["analysis"]["requirement_ids"] == body["draft_ids"]
    assert not any("仅提交一条需求" in note for note in body["notes"])


@pytest.mark.asyncio
async def test_pipeline_api_single_requirement_degrades_honestly(
    pipeline_client: AsyncClient,
) -> None:
    response = await pipeline_client.post(
        "/api/pipeline/run",
        json={"requirements": ["我们想用无人机巡查河道。"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["sessions"]) == 1
    assert body["sessions"][0]["status"] == "completed"
    assert any("仅提交一条需求" in note for note in body["notes"])


@pytest.mark.asyncio
async def test_pipeline_api_rejects_blank_requirement(pipeline_client: AsyncClient) -> None:
    response = await pipeline_client.post(
        "/api/pipeline/run",
        json={"requirements": ["  "]},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_pipeline_api_rejects_unknown_field(pipeline_client: AsyncClient) -> None:
    response = await pipeline_client.post(
        "/api/pipeline/run",
        json={"requirements": ["需求"], "initial_message": "不应存在"},
    )
    assert response.status_code == 422
