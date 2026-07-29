from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_agent_workflow_service
from app.config import Settings
from app.main import create_app
from app.repositories.agent_runs import InMemoryAgentRunRepository
from app.repositories.capabilities import InMemoryCapabilityRepository
from app.repositories.requirements import InMemoryRequirementRepository
from app.services.agent_workflow import AgentWorkflowService
from tests.helpers.agents import capability_profile, complete_requirement


@pytest.fixture
async def agent_client() -> AsyncIterator[tuple[AsyncClient, str]]:
    requirement = complete_requirement()
    requirement_repository = InMemoryRequirementRepository()
    await requirement_repository.save(requirement)
    capability_repository = InMemoryCapabilityRepository()
    await capability_repository.save(capability_profile())
    service = AgentWorkflowService(
        requirement_repository=requirement_repository,
        capability_repository=capability_repository,
        run_repository=InMemoryAgentRunRepository(),
    )
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_agent_workflow_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, str(requirement.id)


@pytest.mark.asyncio
async def test_agent_api_runs_traceable_flow_and_requires_human_confirmation(
    agent_client: tuple[AsyncClient, str],
) -> None:
    client, requirement_id = agent_client
    started = await client.post(
        "/api/agent-runs",
        json={
            "requirement_id": requirement_id,
            "as_of": "2026-07-16",
            "allowed_classifications": ["synthetic"],
            "permission_tags": ["analyst"],
            "max_revision_count": 2,
        },
    )

    assert started.status_code == 201
    assert started.json()["status"] == "waiting_for_human"
    run_id = started.json()["run_id"]

    trace = await client.get(f"/api/agent-runs/{run_id}/trace")
    assert trace.status_code == 200
    assert {step["agent_name"] for step in trace.json() if step["agent_name"]} >= {
        "requirement_interview_agent",
        "regional_capability_matching_agent",
        "evidence_safety_review_agent",
    }

    confirmed = await client.post(
        f"/api/agent-runs/{run_id}/confirm",
        json={"approved": True, "notes": "人工确认通过"},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "completed"

    fetched = await client.get(f"/api/agent-runs/{run_id}")
    assert fetched.status_code == 200
    assert fetched.json() == confirmed.json()


@pytest.mark.asyncio
async def test_agent_api_returns_stable_not_found_error_without_echo(
    agent_client: tuple[AsyncClient, str],
) -> None:
    client, _requirement_id = agent_client
    missing = "00000000-0000-0000-0000-000000009999"
    response = await client.post(
        "/api/agent-runs",
        json={
            "requirement_id": missing,
            "as_of": "2026-07-16",
            "allowed_classifications": ["synthetic"],
            "permission_tags": ["analyst"],
            "max_revision_count": 2,
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "AGENT_REQUIREMENT_NOT_FOUND"
