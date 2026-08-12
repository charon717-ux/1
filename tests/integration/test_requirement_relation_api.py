from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_requirement_relation_service
from app.config import Settings
from app.main import create_app
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.domain import RequirementDraft
from app.services.requirement_relation_service import RequirementRelationService
from tests.helpers.agents import complete_requirement, fact

LEFT_ID = UUID("00000000-0000-0000-0000-000000007001")
RIGHT_ID = UUID("00000000-0000-0000-0000-000000007002")
MISSING_ID = "00000000-0000-0000-0000-000000009999"


def _operate_requirement(requirement_id: UUID) -> RequirementDraft:
    """A draft whose title maps onto the finite OPERATE action vocabulary."""

    draft = complete_requirement(requirement_id=requirement_id)
    return draft.model_copy(update={"title": fact("在A区开展河道巡查")})


@pytest.fixture
async def relation_client() -> AsyncIterator[AsyncClient]:
    repository = InMemoryRequirementRepository()
    await repository.save(_operate_requirement(LEFT_ID))
    await repository.save(_operate_requirement(RIGHT_ID))
    service = RequirementRelationService(requirement_repository=repository)
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_requirement_relation_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_analyze_detects_duplicate_and_reports_structured_summary(
    relation_client: AsyncClient,
) -> None:
    response = await relation_client.post(
        "/api/requirement-relations/analyze",
        json={"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["requirement_count"] == 2
    assert body["engine_version"] == "2.0.1"
    assert body["analysis_id"].startswith("ana-")

    rule_ids = {relation["rule_id"] for relation in body["relations"]}
    assert "DUPLICATE_EXACT_NORMALIZED" in rule_ids
    assert body["summary"]["duplicate_count"] >= 1

    # Unary information gaps are reported by default (time window etc. missing).
    issue_types = {issue["relation_type"] for issue in body["issues"]}
    assert "information_gap" in issue_types
    assert body["summary"]["information_gap_count"] >= 1

    # Dependency graph covers both requirements and reports no fabricated cycles.
    graph = body["dependency_graph"]
    assert sorted(graph["node_ids"]) == sorted([str(LEFT_ID), str(RIGHT_ID)])
    assert graph["cycles"] == []

    # Capacity checks are honestly deferred, not silently skipped.
    deferred_ids = {check["rule_id"] for check in body["deferred_checks"]}
    assert "RESOURCE_CAPACITY_EXCEEDED" in deferred_ids

    # Every relation and issue must carry an explicit judgment basis.
    for relation in body["relations"]:
        assert relation["explanation"]
        assert relation["rule_id"]
    for issue in body["issues"]:
        assert issue["explanation"]
        assert issue["requires_human_review"] is True


@pytest.mark.asyncio
async def test_analyze_is_deterministic_across_calls(
    relation_client: AsyncClient,
) -> None:
    payload = {"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)]}
    first = await relation_client.post("/api/requirement-relations/analyze", json=payload)
    second = await relation_client.post("/api/requirement-relations/analyze", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    first_body = first.json()
    second_body = second.json()
    first_body.pop("analyzed_at")
    second_body.pop("analyzed_at")
    assert first_body == second_body


@pytest.mark.asyncio
async def test_analyze_can_exclude_information_gaps(
    relation_client: AsyncClient,
) -> None:
    response = await relation_client.post(
        "/api/requirement-relations/analyze",
        json={
            "requirement_ids": [str(LEFT_ID), str(RIGHT_ID)],
            "include_information_gaps": False,
        },
    )

    assert response.status_code == 200
    body = response.json()
    issue_types = {issue["relation_type"] for issue in body["issues"]}
    assert "information_gap" not in issue_types
    assert body["summary"]["information_gap_count"] == 0


@pytest.mark.asyncio
async def test_analyze_rejects_fewer_than_two_distinct_requirements(
    relation_client: AsyncClient,
) -> None:
    response = await relation_client.post(
        "/api/requirement-relations/analyze",
        json={"requirement_ids": [str(LEFT_ID), str(LEFT_ID)]},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS"


@pytest.mark.asyncio
async def test_analyze_rejects_invalid_requirement_id(
    relation_client: AsyncClient,
) -> None:
    response = await relation_client.post(
        "/api/requirement-relations/analyze",
        json={"requirement_ids": ["not-a-uuid", str(LEFT_ID)]},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_INVALID_REQUIREMENT_ID"


@pytest.mark.asyncio
async def test_analyze_returns_stable_not_found_error(
    relation_client: AsyncClient,
) -> None:
    response = await relation_client.post(
        "/api/requirement-relations/analyze",
        json={"requirement_ids": [str(LEFT_ID), MISSING_ID]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND"
