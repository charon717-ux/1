"""Phase 4A policy-evidence API endpoints.

* ``POST /api/policy-evidence/search`` -- reuse the upgraded ``search_policy_evidence``
  tool (filter-first retrieval + page/version-aware V2 references) with a
  DB-backed :class:`PolicyVersionProvider`.
* ``GET /api/policies/{policy_id}/versions`` -- a policy document and its versions.
* ``GET /api/policy-versions/{version_id}`` -- one concrete version.
* ``POST /api/policy-versions/{version_id}/applicability`` -- deterministic
  applicability verdict under a query date + jurisdiction.

All endpoints are deterministic; none call a paid model. Missing data yields a
404 (never a guessed value).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_knowledge_service
from app.db.session import get_db_session, get_sync_session
from app.repositories.policy import SqlAlchemyPolicyRepository, SyncPolicyVersionProvider
from app.schemas.policy_evidence import (
    PolicyApplicability,
    PolicyApplicabilityRequest,
    PolicyVersion,
    PolicyWithVersions,
)
from app.services.knowledge import KnowledgeRetrievalService
from app.services.policy_applicability import query_context_from_jurisdiction_id
from app.tools.policy_evidence_tool import (
    PolicyEvidenceOutput,
    SearchPolicyEvidenceArgs,
    SearchPolicyEvidenceTool,
)

router = APIRouter(prefix="/api/policy-evidence", tags=["policy-evidence"])


def get_policy_repository(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SqlAlchemyPolicyRepository:
    return SqlAlchemyPolicyRepository(session)


@asynccontextmanager
async def get_policy_version_provider() -> AsyncIterator[SyncPolicyVersionProvider]:
    """Yield the synchronous DB-backed PolicyVersionProvider for the search tool.

    Injected as a dependency so tests can override it with a fake provider
    without touching the live database.
    """
    with get_sync_session() as sync_session:
        yield SyncPolicyVersionProvider(sync_session)


@router.post("/search", response_model=PolicyEvidenceOutput)
async def search_policy_evidence(
    args: SearchPolicyEvidenceArgs,
    knowledge_service: Annotated[KnowledgeRetrievalService, Depends(get_knowledge_service)],
    provider: Annotated[SyncPolicyVersionProvider, Depends(get_policy_version_provider)],
) -> PolicyEvidenceOutput:
    # The provider resolves a retrieval document_id to its policy version.
    tool = SearchPolicyEvidenceTool(knowledge_service, version_provider=provider)
    return await tool.execute(args)


@router.get(
    "/policies/{policy_id}/versions",
    response_model=PolicyWithVersions,
    responses={status.HTTP_404_NOT_FOUND: {"description": "policy not found"}},
)
async def list_policy_versions(
    policy_id: str,
    repository: Annotated[SqlAlchemyPolicyRepository, Depends(get_policy_repository)],
) -> PolicyWithVersions:
    policy = await repository.get_policy(policy_id)
    if policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"policy {policy_id} not found",
        )
    versions = await repository.list_versions(policy_id)
    return PolicyWithVersions(policy=policy, versions=versions)


@router.get(
    "/versions/{version_id}",
    response_model=PolicyVersion,
    responses={status.HTTP_404_NOT_FOUND: {"description": "version not found"}},
)
async def get_policy_version(
    version_id: str,
    repository: Annotated[SqlAlchemyPolicyRepository, Depends(get_policy_repository)],
) -> PolicyVersion:
    version = await repository.get_version(version_id)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"policy version {version_id} not found",
        )
    return version


@router.post(
    "/versions/{version_id}/applicability",
    response_model=PolicyApplicability,
    responses={status.HTTP_404_NOT_FOUND: {"description": "version not found"}},
)
async def evaluate_version_applicability(
    version_id: str,
    request: PolicyApplicabilityRequest,
    repository: Annotated[SqlAlchemyPolicyRepository, Depends(get_policy_repository)],
) -> PolicyApplicability:
    version = await repository.get_version(version_id)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"policy version {version_id} not found",
        )
    ctx = query_context_from_jurisdiction_id(request.jurisdiction_id, request.query_date)
    from app.services.policy_applicability import evaluate_version_applicability

    return evaluate_version_applicability(version, ctx)
