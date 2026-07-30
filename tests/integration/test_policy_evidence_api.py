"""Integration tests for the Phase 4A policy-evidence API endpoints.

All offline over ASGI against an in-memory SQLite database. The search endpoint
provider + knowledge service are overridden with fakes so the test exercises the
endpoint wiring (request -> tool -> V2 response) without a live index.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db_session, get_knowledge_service
from app.api.policy_evidence_routes import get_policy_version_provider
from app.db.base import Base
from app.db.models import PolicyDocumentRecord, PolicyVersionRecord
from app.main import create_app
from app.schemas.domain import EvidenceReference
from app.schemas.policy_evidence import (
    ApplicabilityStatus,
    JurisdictionScope,
    PolicyStatus,
    PolicyVersion,
)
from app.schemas.retrieval import KnowledgeChunk, RetrievalHit, RetrievalResponse

KNOWN_DOC_ID = uuid4()
POLICY_ID = "P-LOW-ALT-001"
VERSION_ID = "V-LOW-ALT-001"


def _make_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    return engine


async def _seed(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        session.add(
            PolicyDocumentRecord(
                policy_id=POLICY_ID,
                policy_family_id=POLICY_ID,
                title="低空飞行管理暂行规定",
                document_number="BJ〔2020〕1号",
                knowledge_document_id=KNOWN_DOC_ID,
                issuing_authorities=["air_authority"],
                jurisdiction_scope={"province_codes": ["CN-BJ"]},
            )
        )
        session.add(
            PolicyVersionRecord(
                version_id=VERSION_ID,
                policy_id=POLICY_ID,
                version_label="2020版",
                publication_date=date(2020, 1, 1),
                effective_from=date(2020, 2, 1),
                status=PolicyStatus.EFFECTIVE.value,
                issuing_authorities=["air_authority"],
                jurisdiction_scope={"province_codes": ["CN-BJ"]},
                supersedes_version_ids=[],
                superseded_by_version_ids=[],
                amends_version_ids=[],
                amended_by_version_ids=[],
                repeals_version_ids=[],
                repealed_by_version_ids=[],
                references_version_ids=[],
            )
        )
        await session.commit()


def _override_db_session(engine):
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _override():
        async with maker() as session:
            yield session

    return _override


class _FakeKnowledge:
    def __init__(self, document_id: UUID) -> None:
        ev = EvidenceReference(
            document_id=document_id,
            chunk_id="c1",
            title="低空飞行管理暂行规定",
            source_url=None,
            quoted_summary="无人机飞行需提前申报。",
            supports_claim="提供政策依据",
            effective_at=None,
            jurisdiction_id="CN-BJ",
        )
        chunk = KnowledgeChunk(
            chunk_id="c1",
            document_id=document_id,
            ordinal=0,
            content="无人机飞行需提前向空管部门申报空域。",
            start_char=0,
            end_char=18,
            page_start=3,
            page_end=3,
            embedding=[0.0, 0.0, 0.0, 0.0],
            permission_tags=["public"],
        )
        hit = RetrievalHit(
            evidence=ev,
            chunk=chunk,
            keyword_score=0.9,
            vector_score=0.9,
            hybrid_score=0.9,
            final_score=0.9,
        )
        self._response = RetrievalResponse(filtered_candidate_count=1, results=[hit])

    async def search(self, query: object) -> RetrievalResponse:
        return self._response


class _FakeProvider:
    def resolve_for_document(self, document_id: object) -> PolicyVersion | None:
        if document_id != KNOWN_DOC_ID:
            return None
        return PolicyVersion(
            version_id=VERSION_ID,
            policy_id=POLICY_ID,
            version_label="2020版",
            document_number="BJ〔2020〕1号",
            effective_from=date(2020, 2, 1),
            status=PolicyStatus.EFFECTIVE,
            jurisdiction_scope=JurisdictionScope(province_codes=["CN-BJ"]),
        )


@pytest.fixture
async def client():
    engine = _make_engine()
    await _seed(engine)
    app = create_app()
    app.dependency_overrides[get_knowledge_service] = lambda: _FakeKnowledge(KNOWN_DOC_ID)
    app.dependency_overrides[get_policy_version_provider] = lambda: _FakeProvider()
    app.dependency_overrides[get_db_session] = _override_db_session(engine)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await engine.dispose()


async def test_list_policy_versions(client: AsyncClient) -> None:
    resp = await client.get(f"/api/policy-evidence/policies/{POLICY_ID}/versions")
    assert resp.status_code == 200
    body = resp.json()
    assert body["policy"]["policy_id"] == POLICY_ID
    assert body["policy"]["document_number"] == "BJ〔2020〕1号"
    assert len(body["versions"]) == 1
    assert body["versions"][0]["version_id"] == VERSION_ID


async def test_list_policy_versions_404(client: AsyncClient) -> None:
    resp = await client.get("/api/policy-evidence/policies/MISSING/versions")
    assert resp.status_code == 404


async def test_get_policy_version_ok_and_404(client: AsyncClient) -> None:
    resp = await client.get(f"/api/policy-evidence/versions/{VERSION_ID}")
    assert resp.status_code == 200
    assert resp.json()["status"] == PolicyStatus.EFFECTIVE.value

    missing = await client.get("/api/policy-evidence/versions/NO-SUCH")
    assert missing.status_code == 404


async def test_evaluate_applicability_applicable_and_mismatch(client: AsyncClient) -> None:
    applicable = await client.post(
        f"/api/policy-evidence/versions/{VERSION_ID}/applicability",
        json={"query_date": "2024-01-01", "jurisdiction_id": "CN-BJ"},
    )
    assert applicable.status_code == 200
    assert applicable.json()["status"] == ApplicabilityStatus.APPLICABLE.value

    mismatch = await client.post(
        f"/api/policy-evidence/versions/{VERSION_ID}/applicability",
        json={"query_date": "2024-01-01", "jurisdiction_id": "CN-SH"},
    )
    assert mismatch.status_code == 200
    assert mismatch.json()["status"] == ApplicabilityStatus.JURISDICTION_MISMATCH.value

    not_found = await client.post(
        "/api/policy-evidence/versions/NO-SUCH/applicability",
        json={"query_date": "2024-01-01", "jurisdiction_id": "CN-BJ"},
    )
    assert not_found.status_code == 404


async def test_search_returns_v2_with_applicability(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/policy-evidence/search",
        json={
            "query": "无人机飞行申报",
            "jurisdiction_id": "CN-BJ",
            "scenario_type": "河道巡检",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["policy_evidence"]) == 1
    ref = body["policy_evidence"][0]
    assert ref["locator"]["locator_type"] == "page"
    assert ref["locator"]["page_start"] == 3
    assert ref["applicability"]["status"] == ApplicabilityStatus.APPLICABLE.value
    assert ref["policy_status"] == PolicyStatus.EFFECTIVE.value
    assert body["has_applicable_evidence"] is True
