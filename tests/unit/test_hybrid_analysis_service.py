"""Unit tests for :class:`HybridConflictAnalysisService` (phase 3 API layer).

All offline: in-memory repository, real phase-2 relation service, scripted
fake LLM clients. No network and no paid API is ever touched — the real
provider tests assert that authorization fails *before* any client is built.
"""

from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest

from app.config import Settings
from app.exceptions import ApiError
from app.llm.base import LLMClient
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.hybrid_api import HybridConflictAnalysisRequest
from app.schemas.semantic_conflict import FinalStatus
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.requirement_relation_service import (
    RequirementRelationError,
    RequirementRelationService,
)
from tests.helpers.agents import complete_requirement, fact
from tests.helpers.semantic_fixtures import ScriptedLLMClient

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


def fake_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, environment="test", **overrides)  # type: ignore[arg-type]


def live_settings(*, allow_live: bool) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        llm_provider="openai_compatible",
        llm_api_base="https://example.com/v1",
        llm_api_key="sk-unit-test-key",
        llm_model="real-model-v1",
        allow_live_semantic_analysis=allow_live,
    )


async def seeded_relation_service(
    *,
    departments: tuple[str, str] = ("水务部门", "城管部门"),
) -> tuple[RequirementRelationService, InMemoryRequirementRepository, list[str]]:
    repo = InMemoryRequirementRepository()
    ids: list[str] = []
    for department in departments:
        draft = complete_requirement(requirement_id=uuid4()).model_copy(
            update={
                "title": fact("开展A区河道巡查"),
                "department_alias": fact(department),
            }
        )
        await repo.save(draft)
        ids.append(str(draft.id))
    return RequirementRelationService(repo), repo, ids


def build_service(
    relation_service: RequirementRelationService,
    settings: Settings,
    *,
    llm_client_factory: object | None = None,
) -> HybridConflictAnalysisService:
    return HybridConflictAnalysisService(
        relation_service=relation_service,
        settings=settings,
        llm_client_factory=llm_client_factory,  # type: ignore[arg-type]
    )


# --------------------------------------------------------------------------- #
# deterministic-only path and budgets
# --------------------------------------------------------------------------- #
async def test_semantic_disabled_forces_llm_budget_to_zero() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, max_llm_calls=3)
    )
    assert response.usage.llm_calls_used == 0
    assert response.semantic_decisions == []
    assert response.semantic_analysis_enabled is False
    assert response.merged_relations  # deterministic baseline preserved


async def test_client_llm_budget_shrinks_the_server_cap() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(
        relation_service,
        fake_settings(),
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    )
    response = await service.analyze(
        HybridConflictAnalysisRequest(
            requirement_ids=ids, enable_semantic_analysis=True, max_llm_calls=1
        )
    )
    assert response.usage.llm_calls_used <= 1


async def test_zero_llm_budget_with_semantic_enabled_never_builds_an_agent() -> None:
    relation_service, _, ids = await seeded_relation_service()

    def forbidden_factory() -> LLMClient:
        raise AssertionError("no LLM client may be built with a zero budget")

    service = build_service(relation_service, fake_settings(), llm_client_factory=forbidden_factory)
    response = await service.analyze(
        HybridConflictAnalysisRequest(
            requirement_ids=ids, enable_semantic_analysis=True, max_llm_calls=0
        )
    )
    assert response.usage.llm_calls_used == 0
    assert response.semantic_decisions == []
    assert response.semantic_analysis_enabled is False


async def test_zero_tool_budget_still_produces_deterministic_baseline() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, max_tool_calls=0)
    )
    # Budget exhaustion is a business degradation, never an exception.
    assert response.final_status is not FinalStatus.FAILED
    assert response.merged_relations
    assert response.usage.tool_calls_used == 0


# --------------------------------------------------------------------------- #
# provider policy
# --------------------------------------------------------------------------- #
async def test_fake_provider_semantic_analysis_is_allowed_without_live_opt_in() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(
        relation_service,
        fake_settings(),
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    )
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
    )
    assert response.semantic_analysis_enabled is True
    assert response.semantic_decisions


async def test_live_provider_without_opt_in_is_a_stable_config_error() -> None:
    relation_service, _, ids = await seeded_relation_service()

    def forbidden_factory() -> LLMClient:
        raise AssertionError("unauthorized request must never build an LLM client")

    service = build_service(
        relation_service,
        live_settings(allow_live=False),
        llm_client_factory=forbidden_factory,
    )
    with pytest.raises(ApiError) as excinfo:
        await service.analyze(
            HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
        )
    assert excinfo.value.status_code == 403
    assert excinfo.value.code == "LIVE_SEMANTIC_ANALYSIS_NOT_AUTHORIZED"
    # The stable error must never leak the configured secret.
    assert "sk-unit-test-key" not in excinfo.value.message


async def test_live_provider_without_opt_in_never_silently_falls_back_to_fake() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, live_settings(allow_live=False))
    with pytest.raises(ApiError):
        await service.analyze(
            HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
        )


async def test_live_provider_with_opt_in_uses_the_injected_client() -> None:
    relation_service, _, ids = await seeded_relation_service()
    calls: list[str] = []

    def factory() -> LLMClient:
        calls.append("built")
        return ScriptedLLMClient([FINAL_DUPLICATE])

    service = build_service(
        relation_service, live_settings(allow_live=True), llm_client_factory=factory
    )
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
    )
    assert calls == ["built"]
    assert response.semantic_analysis_enabled is True


async def test_disabled_semantic_analysis_skips_authorization_entirely() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, live_settings(allow_live=False))
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=False)
    )
    assert response.final_status is not FinalStatus.FAILED


# --------------------------------------------------------------------------- #
# usage truthfulness
# --------------------------------------------------------------------------- #
async def test_fake_provider_never_fabricates_tokens_or_cost() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(
        relation_service,
        fake_settings(),
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    )
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
    )
    usage = response.usage
    assert usage.prompt_tokens is None
    assert usage.completion_tokens is None
    assert usage.total_tokens is None
    assert usage.estimated_cost is None
    assert usage.cost_currency is None
    assert usage.cost_is_estimate is False
    # But the call accounting itself stays truthful.
    assert usage.llm_calls_used >= 1


async def test_no_cost_is_invented_without_a_price_table() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(
        relation_service,
        live_settings(allow_live=True),
        llm_client_factory=lambda: ScriptedLLMClient([FINAL_DUPLICATE]),
    )
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
    )
    assert response.usage.estimated_cost is None
    assert response.usage.cost_is_estimate is False


# --------------------------------------------------------------------------- #
# request/resource errors surface as HTTP errors, not 200 bodies
# --------------------------------------------------------------------------- #
async def test_invalid_requirement_id_maps_to_400() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    with pytest.raises(RequirementRelationError) as excinfo:
        await service.analyze(HybridConflictAnalysisRequest(requirement_ids=[ids[0], "not-a-uuid"]))
    assert excinfo.value.status_code == 400
    assert excinfo.value.code == "RELATION_ANALYSIS_INVALID_REQUIREMENT_ID"


async def test_missing_requirement_maps_to_404() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    with pytest.raises(RequirementRelationError) as excinfo:
        await service.analyze(HybridConflictAnalysisRequest(requirement_ids=[ids[0], str(uuid4())]))
    assert excinfo.value.status_code == 404
    assert excinfo.value.code == "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND"


# --------------------------------------------------------------------------- #
# single-requirement completeness-only path
# --------------------------------------------------------------------------- #
async def test_single_requirement_runs_completeness_only() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    response = await service.analyze(HybridConflictAnalysisRequest(requirement_ids=[ids[0]]))
    assert response.requirement_count == 1
    assert response.merged_relations == []
    assert response.semantic_decisions == []
    assert response.deterministic_result == {}
    assert any("不构成跨部门关系分析" in note for note in response.notes)
    assert response.usage.llm_calls_used == 0
    assert response.usage.tool_calls_used == 1
    assert response.agent_trace  # truthful completeness tool record


async def test_single_requirement_with_semantic_enabled_notes_no_candidates() -> None:
    relation_service, _, ids = await seeded_relation_service()

    def forbidden_factory() -> LLMClient:
        raise AssertionError("single-requirement path must never call the LLM")

    service = build_service(relation_service, fake_settings(), llm_client_factory=forbidden_factory)
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=[ids[0]], enable_semantic_analysis=True)
    )
    assert response.semantic_analysis_enabled is False
    assert any("未调用语义分析" in note for note in response.notes)


async def test_single_unknown_requirement_maps_to_404() -> None:
    relation_service, _, _ = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    with pytest.raises(RequirementRelationError) as excinfo:
        await service.analyze(HybridConflictAnalysisRequest(requirement_ids=[str(uuid4())]))
    assert excinfo.value.status_code == 404


# --------------------------------------------------------------------------- #
# idempotency and stability
# --------------------------------------------------------------------------- #
async def test_analysis_is_idempotent_and_never_mutates_requirements() -> None:
    relation_service, repo, ids = await seeded_relation_service()
    before = [await repo.get(UUID(raw)) for raw in ids]
    service = build_service(relation_service, fake_settings())
    first = await service.analyze(HybridConflictAnalysisRequest(requirement_ids=ids))
    second = await service.analyze(HybridConflictAnalysisRequest(requirement_ids=ids))
    assert first.analysis_id == second.analysis_id
    assert first.merged_relations == second.merged_relations
    assert first.final_status == second.final_status
    after = [await repo.get(UUID(raw)) for raw in ids]
    assert before == after


async def test_requirement_ids_echo_is_sorted_and_stable() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=list(reversed(sorted(ids))))
    )
    assert response.requirement_ids == sorted(ids)


async def test_include_information_gaps_false_filters_gap_issues() -> None:
    relation_service, _, ids = await seeded_relation_service()
    service = build_service(relation_service, fake_settings())
    response = await service.analyze(
        HybridConflictAnalysisRequest(requirement_ids=ids, include_information_gaps=False)
    )
    assert all(issue.get("relation_type") != "information_gap" for issue in response.issues)


# --------------------------------------------------------------------------- #
# P2-6B web search tool registration gate
# --------------------------------------------------------------------------- #
class _RecordingWebSearchService:
    def __init__(self) -> None:
        self.calls: int = 0

    async def search(self, args: object) -> object:
        self.calls += 1
        return None


def _service_with_web_search(
    relation_service: RequirementRelationService,
    settings: Settings,
    *,
    web_search_service: object | None,
) -> HybridConflictAnalysisService:
    return HybridConflictAnalysisService(
        relation_service=relation_service,
        settings=settings,
        web_search_service=web_search_service,  # type: ignore[arg-type]
    )


async def test_web_search_tool_not_registered_when_server_disallows() -> None:
    relation_service, _, _ = await seeded_relation_service()
    service = _service_with_web_search(
        relation_service,
        fake_settings(allow_web_search=False),
        web_search_service=_RecordingWebSearchService(),
    )
    registry = service._build_tool_registry(
        HybridConflictAnalysisRequest(requirement_ids=["r1", "r2"], enable_policy_evidence=True)
    )
    assert "search_web" not in registry.names()


async def test_web_search_tool_not_registered_when_policy_evidence_off() -> None:
    relation_service, _, _ = await seeded_relation_service()
    service = _service_with_web_search(
        relation_service,
        fake_settings(allow_web_search=True),
        web_search_service=_RecordingWebSearchService(),
    )
    registry = service._build_tool_registry(
        HybridConflictAnalysisRequest(requirement_ids=["r1", "r2"])
    )
    assert "search_web" not in registry.names()


async def test_web_search_tool_registered_only_when_both_gates_pass() -> None:
    relation_service, _, _ = await seeded_relation_service()
    service = _service_with_web_search(
        relation_service,
        fake_settings(allow_web_search=True),
        web_search_service=_RecordingWebSearchService(),
    )
    registry = service._build_tool_registry(
        HybridConflictAnalysisRequest(requirement_ids=["r1", "r2"], enable_policy_evidence=True)
    )
    assert "search_web" in registry.names()
    assert "search_policy_evidence" not in registry.names()  # no knowledge service


async def test_web_search_tool_absent_without_an_injected_service() -> None:
    relation_service, _, _ = await seeded_relation_service()
    service = _service_with_web_search(
        relation_service,
        fake_settings(allow_web_search=True),
        web_search_service=None,
    )
    registry = service._build_tool_registry(
        HybridConflictAnalysisRequest(requirement_ids=["r1", "r2"], enable_policy_evidence=True)
    )
    assert "search_web" not in registry.names()
