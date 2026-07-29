from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_readiness_probe
from app.config import Settings
from app.main import create_app
from app.services.readiness import ReadinessResult


class StubReadinessProbe:
    def __init__(self, *, ready: bool) -> None:
        self.ready = ready

    async def check(self) -> ReadinessResult:
        return ReadinessResult(
            ready=self.ready,
            checks={"database": "ok" if self.ready else "unavailable"},
        )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_readiness_probe] = lambda: StubReadinessProbe(ready=True)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_health_endpoint_reports_service_identity(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "low-altitude-requirement-agent",
        "version": "0.1.0",
    }


@pytest.mark.asyncio
async def test_ready_endpoint_reports_dependency_checks(client: AsyncClient) -> None:
    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


@pytest.mark.asyncio
async def test_provider_status_reports_actual_offline_profile_without_secrets(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/providers/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["runtime_mode"] == "offline"
    assert payload["llm"]["provider"] == "fake"
    assert payload["embedding"]["profile"] == "legacy_hash_v1"
    assert payload["reranker"]["provider"] == "none"
    assert "api_key" not in response.text


@pytest.mark.asyncio
async def test_ready_endpoint_returns_503_when_database_is_unavailable() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_readiness_probe] = lambda: StubReadinessProbe(ready=False)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }
