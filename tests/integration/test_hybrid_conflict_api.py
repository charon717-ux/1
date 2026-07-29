"""Integration tests for ``POST /api/requirement-relations/analyze-hybrid``.

All offline over ASGI: in-memory repository, scripted fake LLM. The tests
cover request validation, HTTP error mapping, provider authorization, budget
degradation, trace redaction and the OpenAPI contract.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_hybrid_conflict_analysis_service
from app.config import Settings
from app.llm.base import LLMClient
from app.main import create_app
from app.repositories.requirements import InMemoryRequirementRepository
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.requirement_relation_service import RequirementRelationService
from tests.helpers.agents import complete_requirement, fact
from tests.helpers.semantic_fixtures import ScriptedLLMClient

LEFT_ID = UUID("00000000-0000-0000-0000-000000008001")
RIGHT_ID = UUID("00000000-0000-0000-0000-000000008002")
MISSING_ID = "00000000-0000-0000-0000-000000009999"
ENDPOINT = "/api/requirement-relations/analyze-hybrid"

FINAL_DUPLICATE = json.dumps(
    {
        "action": "FINAL_DECISION",
        "relation_type": "semantic_duplicate",
        "explanation": "两条需求是同一巡查事项的不同表述",
        "confidence": 0.8,
        "conflicting_fields": [],
    },
    ensure_ascii=False,
)


async def seeded_repository() -> InMemoryRequirementRepository:
    repository = InMemoryRequirementRepository()
    for requirement_id, department in ((LEFT_ID, "水务部门"), (RIGHT_ID, "城管部门")):
        draft = complete_requirement(requirement_id=requirement_id).model_copy(
            update={
                "title": fact("开展A区河道巡查"),
                "department_alias": fact(department),
            }
        )
        await repository.save(draft)
    return repository


def make_client(
    repository: InMemoryRequirementRepository,
    *,
    settings: Settings | None = None,
    llm_client_factory: Callable[[], LLMClient] | None = None,
) -> AsyncClient:
    app_settings = settings or Settings(_env_file=None, environment="test")  # type: ignore[call-arg]
    service = HybridConflictAnalysisService(
        relation_service=RequirementRelationService(requirement_repository=repository),
        settings=app_settings,
        llm_client_factory=llm_client_factory,
    )
    app = create_app(app_settings)
    app.dependency_overrides[get_hybrid_conflict_analysis_service] = lambda: service
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def hybrid_client() -> AsyncIterator[AsyncClient]:
    repository = await seeded_repository()
    async with make_client(repository) as client:
        yield client


# --------------------------------------------------------------------------- #
# happy path (deterministic only)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_deterministic_only_analysis_returns_stable_payload(
    hybrid_client: AsyncClient,
) -> None:
    response = await hybrid_client.post(
        ENDPOINT, json={"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)]}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["analysis_id"].startswith("hyb-")
    assert body["requirement_count"] == 2
    assert body["requirement_ids"] == sorted([str(LEFT_ID), str(RIGHT_ID)])
    assert body["semantic_analysis_enabled"] is False
    assert body["semantic_decisions"] == []
    assert body["merged_relations"]  # deterministic duplicate detected
    assert body["deterministic_result"]["relation_count"] >= 1
    assert body["usage"]["llm_calls_used"] == 0
    assert body["usage"]["estimated_cost"] is None
    assert body["usage"]["cost_currency"] is None
    assert body["error_code"] is None
    assert body["final_status"] in {
        "completed",
        "waiting_for_human",
        "needs_more_information",
    }
    # Default requires human confirmation.
    assert body["requires_human_confirmation"] is True
    # Node traces are present and redacted (bounded summaries only).
    assert body["node_traces"]
    for trace in body["node_traces"]:
        assert len(trace["output_summary"]) <= 2000


@pytest.mark.asyncio
async def test_repeated_calls_are_idempotent(hybrid_client: AsyncClient) -> None:
    payload = {"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)]}
    first = (await hybrid_client.post(ENDPOINT, json=payload)).json()
    second = (await hybrid_client.post(ENDPOINT, json=payload)).json()
    assert first["analysis_id"] == second["analysis_id"]
    assert first["merged_relations"] == second["merged_relations"]
    assert first["final_status"] == second["final_status"]


@pytest.mark.asyncio
async def test_include_information_gaps_false_filters_issues(
    hybrid_client: AsyncClient,
) -> None:
    response = await hybrid_client.post(
        ENDPOINT,
        json={
            "requirement_ids": [str(LEFT_ID), str(RIGHT_ID)],
            "include_information_gaps": False,
        },
    )
    assert response.status_code == 200
    issue_types = {issue["relation_type"] for issue in response.json()["issues"]}
    assert "information_gap" not in issue_types


# --------------------------------------------------------------------------- #
# request validation (422 with a stable code)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"requirement_ids": []},
        {"requirement_ids": ["   "]},
        {"requirement_ids": [str(LEFT_ID), str(LEFT_ID)]},
        {"requirement_ids": [str(LEFT_ID)], "unknown_field": True},
        {"requirement_ids": [str(LEFT_ID)], "api_key": "sk-evil"},
        {"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)], "max_llm_calls": 4},
        {"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)], "max_tool_calls": 7},
        {"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)], "max_llm_calls": -1},
    ],
)
async def test_invalid_bodies_are_rejected_with_422(
    hybrid_client: AsyncClient, payload: dict[str, object]
) -> None:
    response = await hybrid_client.post(ENDPOINT, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"


# --------------------------------------------------------------------------- #
# HTTP error mapping for resource errors
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_invalid_requirement_id_maps_to_400(hybrid_client: AsyncClient) -> None:
    response = await hybrid_client.post(
        ENDPOINT, json={"requirement_ids": ["not-a-uuid", str(LEFT_ID)]}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_INVALID_REQUIREMENT_ID"


@pytest.mark.asyncio
async def test_missing_requirement_maps_to_404(hybrid_client: AsyncClient) -> None:
    response = await hybrid_client.post(
        ENDPOINT, json={"requirement_ids": [str(LEFT_ID), MISSING_ID]}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND"


# --------------------------------------------------------------------------- #
# provider authorization
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_live_semantic_analysis_without_opt_in_returns_403() -> None:
    repository = await seeded_repository()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        llm_provider="openai_compatible",
        llm_api_base="https://example.com/v1",
        llm_api_key="sk-integration-test-key",
        llm_model="real-model-v1",
        allow_live_semantic_analysis=False,
    )
    async with make_client(repository, settings=settings) as client:
        response = await client.post(
            ENDPOINT,
            json={
                "requirement_ids": [str(LEFT_ID), str(RIGHT_ID)],
                "enable_semantic_analysis": True,
            },
        )
    assert response.status_code == 403
    body = response.json()
    assert body["error"]["code"] == "LIVE_SEMANTIC_ANALYSIS_NOT_AUTHORIZED"
    # The error must never leak the configured key.
    assert "sk-integration-test-key" not in response.text


@pytest.mark.asyncio
async def test_deterministic_analysis_still_works_when_live_llm_is_locked() -> None:
    repository = await seeded_repository()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        llm_provider="openai_compatible",
        llm_api_base="https://example.com/v1",
        llm_api_key="sk-integration-test-key",
        llm_model="real-model-v1",
        allow_live_semantic_analysis=False,
    )
    async with make_client(repository, settings=settings) as client:
        response = await client.post(
            ENDPOINT, json={"requirement_ids": [str(LEFT_ID), str(RIGHT_ID)]}
        )
    assert response.status_code == 200
    assert response.json()["merged_relations"]


# --------------------------------------------------------------------------- #
# semantic analysis over the fake provider
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_semantic_analysis_with_scripted_decisions() -> None:
    repository = await seeded_repository()
    async with make_client(
        repository,
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    ) as client:
        response = await client.post(
            ENDPOINT,
            json={
                "requirement_ids": [str(LEFT_ID), str(RIGHT_ID)],
                "enable_semantic_analysis": True,
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["semantic_analysis_enabled"] is True
    assert body["semantic_decisions"]
    assert body["usage"]["llm_calls_used"] >= 1
    # Fake mode never fabricates token counts or costs.
    assert body["usage"]["prompt_tokens"] is None
    assert body["usage"]["total_tokens"] is None
    assert body["usage"]["estimated_cost"] is None
    # Redaction: no prompt/system text is echoed back.
    assert "SYSTEM_PROMPT" not in response.text
    assert "sk-" not in response.text


@pytest.mark.asyncio
async def test_semantic_analysis_with_zero_llm_budget_degrades_to_deterministic() -> None:
    repository = await seeded_repository()
    async with make_client(
        repository,
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    ) as client:
        response = await client.post(
            ENDPOINT,
            json={
                "requirement_ids": [str(LEFT_ID), str(RIGHT_ID)],
                "enable_semantic_analysis": True,
                "max_llm_calls": 0,
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["usage"]["llm_calls_used"] == 0
    assert body["semantic_decisions"] == []
    assert body["merged_relations"]  # baseline survives budget degradation
    assert body["final_status"] != "failed"


# --------------------------------------------------------------------------- #
# single-requirement completeness-only path
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_single_requirement_is_completeness_only(hybrid_client: AsyncClient) -> None:
    response = await hybrid_client.post(ENDPOINT, json={"requirement_ids": [str(LEFT_ID)]})
    assert response.status_code == 200
    body = response.json()
    assert body["requirement_count"] == 1
    assert body["merged_relations"] == []
    assert body["semantic_decisions"] == []
    assert any("不构成跨部门关系分析" in note for note in body["notes"])
    assert body["usage"]["llm_calls_used"] == 0


@pytest.mark.asyncio
async def test_single_unknown_requirement_maps_to_404(hybrid_client: AsyncClient) -> None:
    response = await hybrid_client.post(ENDPOINT, json={"requirement_ids": [str(uuid4())]})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND"


# --------------------------------------------------------------------------- #
# OpenAPI contract
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_openapi_documents_the_hybrid_endpoint(hybrid_client: AsyncClient) -> None:
    response = await hybrid_client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    operation = spec["paths"][ENDPOINT]["post"]
    # Assistive-analysis disclaimer, never an approval claim.
    assert "辅助分析" in operation["description"]
    assert "审批" in operation["description"]
    assert {"400", "403", "404", "422"} <= set(operation["responses"])
    schemas = spec["components"]["schemas"]
    assert "HybridConflictAnalysisRequest" in schemas
    assert "HybridConflictAnalysisResponse" in schemas
    request_schema = schemas["HybridConflictAnalysisRequest"]
    assert request_schema["additionalProperties"] is False
    assert request_schema["properties"]["max_llm_calls"]["anyOf"][0]["maximum"] == 3
    assert request_schema["properties"]["max_tool_calls"]["anyOf"][0]["maximum"] == 6
    # The request contract never accepts provider credentials.
    assert "api_key" not in request_schema["properties"]
    assert "provider" not in request_schema["properties"]
