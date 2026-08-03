"""Local backend harness for the F2 REAL-mode E2E smoke test.

This script builds the real FastAPI app, swaps the hybrid-analysis service
dependency for one backed by an **in-memory seeded repository** (no database,
no network, no paid provider), and serves it on ``127.0.0.1:8000``.

It exists ONLY to drive ``frontend/e2e/hybrid-real.spec.ts`` — a Playwright
test that talks to the REAL backend through the Vite dev proxy. The hybrid
endpoint is exercised for real (deterministic rule engine + fake providers);
it is never mocked via ``page.route``.

Provider policy (hard guarantees):
  * ``llm_provider=embedding_provider=fake``, ``reranker_provider=none``
  * ``allow_live_semantic_analysis=False`` (semantic is allowed offline only
    because the provider is ``fake``; no real model call is ever made)

The seeded requirement UUIDs MUST match ``frontend/src/fixtures/realApiScenarios.ts``.
"""

from __future__ import annotations

import asyncio
import sys
from uuid import UUID

from fastapi import FastAPI, Request

from app.api.dependencies import get_hybrid_conflict_analysis_service
from app.config import Settings
from app.main import create_app
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.semantic_conflict import FinalStatus
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.requirement_relation_service import RequirementRelationService
from tests.helpers.agents import complete_requirement, fact

# Test-only scenario control. This state and the control endpoints below are
# registered ONLY when Settings.environment == "test" (which this harness
# always sets). In any production configuration the routes are never mounted
# and the real service is used untouched — there is no backdoor to prod.
_ANALYZE_PATH = "/api/requirement-relations/analyze-hybrid"


class _Scenario:
    delay_ms: int = 0
    forced_final_status: str | None = None
    metrics: dict[str, int] = {"requests": 0, "server_finished": 0}


class ScenarioHybridService(HybridConflictAnalysisService):
    """Wraps the real service to inject test-only delay / forced final_status.

    The real analysis still runs for real (deterministic engine + fake
    providers); only timing and the final_status label are overridden, and only
    because this harness runs with environment="test".
    """

    def __init__(self, real: HybridConflictAnalysisService) -> None:
        super().__init__(
            relation_service=real._relation_service,
            settings=real._settings,
            knowledge_service=real._knowledge_service,
            llm_client_factory=real._llm_client_factory,
            injection_detector=real._injection,
            policy_version_provider=real._policy_version_provider,
        )

    async def analyze(self, payload):  # type: ignore[override]
        _Scenario.metrics["requests"] += 1
        if _Scenario.delay_ms > 0:
            await asyncio.sleep(_Scenario.delay_ms / 1000)
        response = await super().analyze(payload)
        _Scenario.metrics["server_finished"] += 1
        if _Scenario.forced_final_status:
            response.final_status = FinalStatus(_Scenario.forced_final_status)
            if _Scenario.forced_final_status in (
                "needs_more_information",
                "waiting_for_human",
                "manual_intervention_required",
            ):
                response.requires_human_confirmation = True
        return response


HOST = "127.0.0.1"
PORT = 8001

# UUIDs shared with frontend/src/fixtures/realApiScenarios.ts
SEED_IDS: list[UUID] = [
    UUID("00000000-0000-0000-0000-000000008001"),
    UUID("00000000-0000-0000-0000-000000008002"),
    UUID("00000000-0000-0000-0000-000000008003"),
    UUID("00000000-0000-0000-0000-000000008004"),
    UUID("00000000-0000-0000-0000-000000008005"),
    UUID("00000000-0000-0000-0000-000000008006"),
    UUID("00000000-0000-0000-0000-000000008007"),
    UUID("00000000-0000-0000-0000-000000008008"),
]

# 8001/8002 are intentionally near-duplicates so the deterministic engine emits
# a conflict; the rest are distinct complete requirements.
SIMILAR_PAIR: set[UUID] = {
    UUID("00000000-0000-0000-0000-000000008001"),
    UUID("00000000-0000-0000-0000-000000008002"),
}


def seed_repository() -> InMemoryRequirementRepository:
    repository = InMemoryRequirementRepository()
    for index, requirement_id in enumerate(SEED_IDS):
        if requirement_id in SIMILAR_PAIR:
            draft = complete_requirement(requirement_id=requirement_id).model_copy(
                update={
                    "title": fact("开展A区河道巡查"),
                    "department_alias": fact(
                        "水务部门" if requirement_id == SEED_IDS[0] else "城管部门"
                    ),
                }
            )
        else:
            draft = complete_requirement(requirement_id=requirement_id).model_copy(
                update={
                    "title": fact(f"低空巡查需求-{index:02d}"),
                    "department_alias": fact("城管部门"),
                }
            )
        repository.requirements[draft.id] = draft
    return repository


def build_app() -> FastAPI:
    settings = Settings(
        _env_file=None,
        environment="test",
        llm_provider="fake",
        embedding_provider="fake",
        reranker_provider="none",
        allow_live_semantic_analysis=False,
    )
    repository = seed_repository()

    service = HybridConflictAnalysisService(
        relation_service=RequirementRelationService(requirement_repository=repository),
        settings=settings,
    )
    app = create_app(settings)
    app.dependency_overrides[get_hybrid_conflict_analysis_service] = lambda: service

    if settings.environment == "test":
        app.dependency_overrides[get_hybrid_conflict_analysis_service] = lambda: (
            ScenarioHybridService(service)
        )

        @app.post("/api/e2e/__scenario")
        async def set_scenario(request: Request):  # noqa: ANN201
            body = await request.json()
            _Scenario.delay_ms = int(body.get("delay_ms", 0) or 0)
            _Scenario.forced_final_status = body.get("forced_final_status") or None
            _Scenario.metrics = {"requests": 0, "server_finished": 0}
            return {
                "ok": True,
                "scenario": {
                    "delay_ms": _Scenario.delay_ms,
                    "forced_final_status": _Scenario.forced_final_status,
                },
            }

        @app.get("/api/e2e/__scenario/metrics")
        async def get_metrics():  # noqa: ANN201
            return dict(_Scenario.metrics)

    return app


def main() -> None:
    import uvicorn

    app = build_app()
    print(f"[e2e-backend] serving real FastAPI (fake providers) on {HOST}:{PORT}", file=sys.stderr)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
