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

import sys
from uuid import UUID

from fastapi import FastAPI

from app.api.dependencies import get_hybrid_conflict_analysis_service
from app.config import Settings
from app.main import create_app
from app.repositories.requirements import InMemoryRequirementRepository
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.requirement_relation_service import RequirementRelationService
from tests.helpers.agents import complete_requirement, fact

HOST = "127.0.0.1"
PORT = 8000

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
    return app


def main() -> None:
    import uvicorn

    app = build_app()
    print(f"[e2e-backend] serving real FastAPI (fake providers) on {HOST}:{PORT}", file=sys.stderr)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
