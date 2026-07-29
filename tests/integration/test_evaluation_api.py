from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_evaluation_service
from app.config import Settings
from app.main import create_app
from app.schemas.evaluation import EvaluationReport


def report_fixture() -> EvaluationReport:
    return EvaluationReport(
        run_id=UUID("00000000-0000-0000-0000-000000007001"),
        dataset_version="golden-requirements-v1",
        evaluator_version="phase7-evaluator-v1",
        started_at=datetime(2026, 7, 16, tzinfo=UTC),
        completed_at=datetime(2026, 7, 16, 0, 0, 1, tzinfo=UTC),
        total_cases=36,
        passed_cases=35,
        failed_cases=1,
        readiness="needs_review",
        metrics=[],
        case_results=[],
        limitations=["Fake model baseline"],
    )


class StubEvaluationService:
    def __init__(self) -> None:
        self.report = report_fixture()
        self.run_calls = 0

    async def run(self) -> EvaluationReport:
        self.run_calls += 1
        return self.report

    async def latest(self) -> EvaluationReport:
        return self.report

    async def get(self, run_id: UUID) -> EvaluationReport | None:
        return self.report if run_id == self.report.run_id else None


@pytest.fixture
async def evaluation_client() -> AsyncIterator[tuple[AsyncClient, StubEvaluationService]]:
    service = StubEvaluationService()
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_evaluation_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, service


@pytest.mark.asyncio
async def test_evaluation_endpoints_return_versioned_real_run_contract(
    evaluation_client: tuple[AsyncClient, StubEvaluationService],
) -> None:
    client, service = evaluation_client

    run_response = await client.post("/api/evaluations/run")
    summary_response = await client.get("/api/evaluations/summary")
    detail_response = await client.get("/api/evaluations/runs/00000000-0000-0000-0000-000000007001")

    assert run_response.status_code == 201
    assert service.run_calls == 1
    assert summary_response.status_code == 200
    assert detail_response.status_code == 200
    assert summary_response.json()["dataset_version"] == "golden-requirements-v1"


@pytest.mark.asyncio
async def test_unknown_evaluation_run_returns_stable_error(
    evaluation_client: tuple[AsyncClient, StubEvaluationService],
) -> None:
    client, _service = evaluation_client

    response = await client.get("/api/evaluations/runs/00000000-0000-0000-0000-000000007099")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "EVALUATION_RUN_NOT_FOUND"
