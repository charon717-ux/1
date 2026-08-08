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

from app.api.dependencies import (
    get_hybrid_conflict_analysis_service,
    get_requirement_pipeline_service,
)
from app.api.policy_evidence_routes import get_policy_repository
from app.api.report_routes import get_report_requirement_provider
from app.config import Settings
from app.main import create_app
from app.provider_factory import build_interview_dialogue_model, build_interview_model
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.hybrid_api import HybridConflictAnalysisRequest, HybridConflictAnalysisResponse
from app.schemas.interviews import InterviewSession
from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    EvidenceLocator,
    EvidenceReferenceV2,
    EvidenceSupportStatus,
    JurisdictionScope,
    LocatorType,
    PolicyApplicability,
    PolicyDocument,
    PolicyStatus,
    PolicyVersion,
    PolicyVersionRelation,
    PolicyVersionRelationType,
)
from app.schemas.semantic_conflict import (
    FinalStatus,
    SemanticConflictDecision,
    SemanticRelationType,
)
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.interviews import InterviewService
from app.services.relation_report_provider import build_in_memory_report_provider
from app.services.requirement_pipeline_service import RequirementPipelineService
from app.services.requirement_relation_service import RequirementRelationService
from app.services.web_search_service import FakeWebSearchService
from tests.helpers.agents import complete_requirement, fact

# Test-only scenario control. This state and the control endpoints below are
# registered ONLY when Settings.environment == "test" (which this harness
# always sets). In any production configuration the routes are never mounted
# and the real service is used untouched — there is no backdoor to prod.
_ANALYZE_PATH = "/api/requirement-relations/analyze-hybrid"


class _Scenario:
    delay_ms: int = 0
    forced_final_status: str | None = None
    metrics: dict[str, int] = {"requests": 0, "server_finished": 0, "policy_endpoint_hits": 0}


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
            web_search_service=real._web_search_service,
        )

    async def analyze(
        self, payload: HybridConflictAnalysisRequest
    ) -> HybridConflictAnalysisResponse:
        _Scenario.metrics["requests"] += 1
        if _Scenario.delay_ms > 0:
            await asyncio.sleep(_Scenario.delay_ms / 1000)
        response = await super().analyze(payload)
        _Scenario.metrics["server_finished"] += 1
        # Test-only: when the client opts into policy evidence, surface the
        # seeded, page/version-aware references through the REAL analysis result
        # so the frontend Policy Evidence tab exercises the real policy-evidence
        # endpoints (no page.route forging). This mirrors how the harness also
        # overrides final_status — it is a test seam, never prod behavior.
        if payload.enable_policy_evidence:
            decision = SemanticConflictDecision(
                left_requirement_id="00000000-0000-0000-0000-000000008001",
                right_requirement_id="00000000-0000-0000-0000-000000008002",
                relation_type=SemanticRelationType.INSUFFICIENT_INFORMATION,
                explanation="测试用政策证据引用聚合（非真实冲突判定）。",
                confidence=0.0,
                model_name="e2e-seeded",
                prompt_version="e2e",
                policy_evidence_refs=_seeded_policy_evidence_refs(),
            )
            response.semantic_decisions.insert(0, decision)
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

# --------------------------------------------------------------------------- #
# Test-only policy-evidence seeding (Phase 4A endpoints).
#
# These constants + the in-memory repository below are loaded ONLY by this E2E
# harness (environment == "test"). They are never on the production startup
# path, and the production `SqlAlchemyPolicyRepository` is untouched — the
# harness overrides `get_policy_repository` via FastAPI dependency_overrides.
# --------------------------------------------------------------------------- #
POLICY_ID = "POL-CAAC-URSAR-E2E"
POLICY_TITLE = "民用无人驾驶航空器运行安全管理规则"
POLICY_DOC_NUMBER = "CCAR-92"
VERSION_2024 = "VER-URSAR-E2E-2024"
VERSION_2018 = "VER-URSAR-E2E-2018"
# A deliberately non-existent policy/version pair for the 404 error-recovery
# scenario (Real E2E F). The seeded repository genuinely returns 404 for these.
MISSING_POLICY_ID = "POL-NONEXISTENT-E2E"
MISSING_VERSION_ID = "VER-NONEXISTENT-E2E"


class InMemoryPolicyRepository:
    """Async, DB-free stand-in for :class:`SqlAlchemyPolicyRepository`.

    Implements only the three methods the policy-evidence endpoints use. Tracks
    how many endpoint reads it served so the E2E can assert the real policy API
    was actually exercised (no page.route forging on the frontend side).
    """

    def __init__(self) -> None:
        jurisdiction = JurisdictionScope(
            country_code="CN",
            named_regions=["全国"],
            scope_description="中华人民共和国境内",
        )
        doc = PolicyDocument(
            policy_id=POLICY_ID,
            policy_family_id="FAM-CAAC-URSAR-E2E",
            title=POLICY_TITLE,
            normalized_title=POLICY_TITLE,
            document_number=POLICY_DOC_NUMBER,
            knowledge_document_id=UUID("11111111-1111-1111-1111-111111111111"),
            issuing_authorities=["中国民用航空局"],
            policy_level="部门规章",
            jurisdiction_scope=jurisdiction,
        )
        v2024 = PolicyVersion(
            version_id=VERSION_2024,
            policy_id=POLICY_ID,
            version_label="2024年版",
            document_number=POLICY_DOC_NUMBER,
            publication_date="2024-01-01",
            effective_from="2024-04-01",
            effective_to=None,
            status=PolicyStatus.EFFECTIVE,
            status_as_of="2024-04-01",
            issuing_authorities=["中国民用航空局"],
            jurisdiction_scope=jurisdiction,
            source_document_hash=None,
            parser_version="1.0.0",
            extraction_method="deterministic",
            metadata_confidence=0.95,
            requires_human_review=False,
            review_status="auto_extracted",
            supersedes_version_ids=[VERSION_2018],
            superseded_by_version_ids=[],
            amends_version_ids=[],
            amended_by_version_ids=[],
            repeals_version_ids=[],
            repealed_by_version_ids=[],
            references_version_ids=[],
            # Inferred candidate relation: the 2024 version references the 2018
            # version but no explicit source reference confirms it — flagged
            # "待确认" in the UI, never auto-resolved.
            candidate_relations=[
                PolicyVersionRelation(
                    relation_id="REL-CAND-E2E-2018",
                    source_version_id=VERSION_2024,
                    target_version_id=VERSION_2018,
                    relation_type=PolicyVersionRelationType.REFERENCES,
                    extraction_method="deterministic",
                    confidence=0.4,
                    confirmed_by_human=False,
                    is_candidate=True,
                )
            ],
        )
        v2018 = PolicyVersion(
            version_id=VERSION_2018,
            policy_id=POLICY_ID,
            version_label="2018年版",
            document_number=POLICY_DOC_NUMBER,
            publication_date="2018-01-01",
            effective_from="2018-06-01",
            effective_to="2024-04-01",
            status=PolicyStatus.SUPERSEDED,
            status_as_of="2024-04-01",
            issuing_authorities=["中国民用航空局"],
            jurisdiction_scope=jurisdiction,
            source_document_hash=None,
            parser_version="1.0.0",
            extraction_method="deterministic",
            metadata_confidence=0.9,
            requires_human_review=False,
            review_status="auto_extracted",
            supersedes_version_ids=[],
            superseded_by_version_ids=[VERSION_2024],
            amends_version_ids=[],
            amended_by_version_ids=[],
            repeals_version_ids=[],
            repealed_by_version_ids=[],
            references_version_ids=[],
            candidate_relations=[],
        )
        self._policies: dict[str, PolicyDocument] = {POLICY_ID: doc}
        self._versions: dict[str, list[PolicyVersion]] = {POLICY_ID: [v2024, v2018]}

    async def get_policy(self, policy_id: str) -> PolicyDocument | None:
        _Scenario.metrics["policy_endpoint_hits"] += 1
        return self._policies.get(policy_id)

    async def list_versions(self, policy_id: str) -> list[PolicyVersion]:
        _Scenario.metrics["policy_endpoint_hits"] += 1
        versions = self._versions.get(policy_id, [])
        # Mirror the SQL ordering: NULL effective_from first, then ascending.
        return sorted(versions, key=lambda v: (v.effective_from is None, v.effective_from))

    async def get_version(self, version_id: str) -> PolicyVersion | None:
        _Scenario.metrics["policy_endpoint_hits"] += 1
        for versions in self._versions.values():
            for version in versions:
                if version.version_id == version_id:
                    return version
        return None


def _seeded_policy_evidence_refs() -> list[EvidenceReferenceV2]:
    """Three honest, page/version-aware evidence references surfaced into the
    real Hybrid analysis result by the test harness (deterministic).

    * PAGE      — real, locatable evidence (page 12) against the effective version.
    * UNAVAILABLE — honest "cannot locate" evidence (no fabricated page number).
    * MISSING    — points at a policy/version the seeded repo does NOT contain,
                   so the drawer's version-detail fetch returns a real 404.
    """
    applicable = PolicyApplicability(
        status=ApplicabilityStatus.APPLICABLE,
        date_applicability=ApplicabilityStatus.APPLICABLE,
        jurisdiction_applicability=ApplicabilityStatus.APPLICABLE,
        version_applicability=ApplicabilityStatus.APPLICABLE,
        reasons=["版本现行有效", "查询日期在实施日之后", "辖区适用"],
        confidence=0.9,
    )
    missing = PolicyApplicability(
        status=ApplicabilityStatus.MISSING_METADATA,
        date_applicability=ApplicabilityStatus.MISSING_METADATA,
        jurisdiction_applicability=ApplicabilityStatus.MISSING_METADATA,
        version_applicability=ApplicabilityStatus.MISSING_METADATA,
        reasons=["定位信息缺失，无法判定适用性"],
        confidence=0.0,
        requires_human_review=True,
    )
    return [
        EvidenceReferenceV2(
            evidence_id="EVID-E2E-PAGE",
            document_id=UUID("11111111-1111-1111-1111-111111111111"),
            policy_id=POLICY_ID,
            version_id=VERSION_2024,
            title=POLICY_TITLE,
            document_number=POLICY_DOC_NUMBER,
            issuing_authorities=["中国民用航空局"],
            locator=EvidenceLocator(locator_type=LocatorType.PAGE, page_start=12, page_end=12),
            excerpt="民用无人驾驶航空器在管制空域飞行，应当经空中交通管理机构批准。",
            jurisdiction_scope=JurisdictionScope(
                country_code="CN", named_regions=["全国"], scope_description="中华人民共和国境内"
            ),
            publication_date="2024-01-01",
            effective_from="2024-04-01",
            effective_to=None,
            policy_status=PolicyStatus.EFFECTIVE,
            applicability=applicable,
            evidence_support_status=EvidenceSupportStatus.SUPPORTED,
            requires_human_review=False,
        ),
        EvidenceReferenceV2(
            evidence_id="EVID-E2E-UNAVAILABLE",
            document_id=UUID("22222222-2222-2222-2222-222222222222"),
            policy_id=POLICY_ID,
            version_id=VERSION_2024,
            title=POLICY_TITLE,
            document_number=POLICY_DOC_NUMBER,
            issuing_authorities=["中国民用航空局"],
            locator=EvidenceLocator(locator_type=LocatorType.UNAVAILABLE),
            excerpt="该条款来源定位信息缺失，无法精确指向具体页码，引用时请注明。",
            policy_status=PolicyStatus.UNKNOWN,
            applicability=missing,
            evidence_support_status=EvidenceSupportStatus.UNVERIFIABLE,
            requires_human_review=True,
        ),
        EvidenceReferenceV2(
            evidence_id="EVID-E2E-MISSING",
            document_id=UUID("33333333-3333-3333-3333-333333333333"),
            policy_id=MISSING_POLICY_ID,
            version_id=MISSING_VERSION_ID,
            title="未知政策（测试用不存在项）",
            document_number=None,
            issuing_authorities=[],
            locator=EvidenceLocator(locator_type=LocatorType.UNAVAILABLE),
            excerpt="该证据指向的政策或版本在后端不存在，用于验证 404 错误恢复路径。",
            policy_status=PolicyStatus.UNKNOWN,
            applicability=missing,
            evidence_support_status=EvidenceSupportStatus.UNVERIFIABLE,
            requires_human_review=True,
        ),
    ]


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


class _MirroredInterviewRepository(InMemoryInterviewRepository):
    """In-memory interview repo that mirrors every draft into the shared
    requirement repository.

    The SQL backend's interview/requirement repositories share the same
    ``RequirementDraftRecord`` table, so a draft saved by the interview repo is
    immediately visible to the hybrid analysis loader. The in-memory repos have
    separate dicts, so this wrapper reproduces that shared visibility for the
    test harness — otherwise the pipeline's freshly-extracted drafts would 404
    in the seeded requirement repo.
    """

    def __init__(self, requirement_repository: InMemoryRequirementRepository) -> None:
        super().__init__()
        self._requirements = requirement_repository

    async def save(self, session: InterviewSession) -> None:
        await super().save(session)
        await self._requirements.save(session.draft)


def build_pipeline_service(
    hybrid_service: HybridConflictAnalysisService,
    settings: Settings,
    requirement_repository: InMemoryRequirementRepository,
) -> RequirementPipelineService:
    """Test-only one-shot pipeline service (no database, no network).

    The interview subsystem runs against in-memory repositories with the
    deterministic fake extraction model; extracted drafts are mirrored into the
    seeded requirement repository so the real hybrid analysis can resolve them.
    """
    return RequirementPipelineService(
        interview_service=InterviewService(
            repository=_MirroredInterviewRepository(requirement_repository),
            document_repository=InMemoryDocumentRepository(),
            extraction_model=build_interview_model(settings),
            dialogue_model=build_interview_dialogue_model(settings),
        ),
        hybrid_service=hybrid_service,
    )


def build_app() -> FastAPI:
    settings = Settings(
        _env_file=None,
        environment="test",
        llm_provider="fake",
        embedding_provider="fake",
        reranker_provider="none",
        allow_live_semantic_analysis=False,
        allow_web_search=True,
    )
    repository = seed_repository()

    service = HybridConflictAnalysisService(
        relation_service=RequirementRelationService(requirement_repository=repository),
        settings=settings,
        web_search_service=FakeWebSearchService(allow_web_search=True),
    )
    app = create_app(settings)
    app.dependency_overrides[get_hybrid_conflict_analysis_service] = lambda: service

    if settings.environment == "test":
        app.dependency_overrides[get_hybrid_conflict_analysis_service] = lambda: (
            ScenarioHybridService(service)
        )
        # P2-6A one-shot pipeline: extract free-text requirements (in-memory
        # interview repos + fake extraction) then run the REAL seeded hybrid
        # analysis. The scenario wrapper applies delay/forced status + the
        # seeded policy-evidence injection exactly like the direct endpoint.
        app.dependency_overrides[get_requirement_pipeline_service] = lambda: build_pipeline_service(
            ScenarioHybridService(service), settings, repository
        )
        # Seed the Phase 4A policy-evidence endpoints with an in-memory repo so
        # the real FastAPI policy API is exercised end-to-end. Production keeps
        # the SQL-backed repository; this override is test-only.
        policy_repo = InMemoryPolicyRepository()
        app.dependency_overrides[get_policy_repository] = lambda: policy_repo
        # P1-2 report export: resolve requirement texts from the same seeded
        # in-memory repository so the "导出报告" button works end-to-end.
        app.dependency_overrides[get_report_requirement_provider] = lambda: (
            build_in_memory_report_provider(repository)
        )

        @app.post("/api/e2e/__scenario")
        async def set_scenario(request: Request) -> dict[str, object]:
            body = await request.json()
            _Scenario.delay_ms = int(body.get("delay_ms", 0) or 0)
            _Scenario.forced_final_status = body.get("forced_final_status") or None
            _Scenario.metrics = {"requests": 0, "server_finished": 0, "policy_endpoint_hits": 0}
            return {
                "ok": True,
                "scenario": {
                    "delay_ms": _Scenario.delay_ms,
                    "forced_final_status": _Scenario.forced_final_status,
                },
            }

        @app.get("/api/e2e/__scenario/metrics")
        async def get_metrics() -> dict[str, int]:
            return dict(_Scenario.metrics)

    return app


def main() -> None:
    import uvicorn

    app = build_app()
    print(f"[e2e-backend] serving real FastAPI (fake providers) on {HOST}:{PORT}", file=sys.stderr)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
