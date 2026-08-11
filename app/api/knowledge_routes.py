from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import get_knowledge_service
from app.schemas.retrieval import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentListResponse,
    KnowledgeIndexResponse,
    RetrievalQuery,
    RetrievalResponse,
)
from app.services.knowledge import KnowledgeRetrievalService

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/documents", response_model=KnowledgeDocumentListResponse)
async def list_indexed_knowledge_documents(
    service: Annotated[KnowledgeRetrievalService, Depends(get_knowledge_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> KnowledgeDocumentListResponse:
    """List metadata for documents that are already available to RAG.

    This endpoint is deliberately separate from retrieval: it has no query,
    ranking, scope bypass, or evidence decision side effects.
    """

    return await service.list_indexed_documents(limit=limit, offset=offset)


@router.post(
    "/documents",
    response_model=KnowledgeIndexResponse,
    status_code=status.HTTP_201_CREATED,
)
async def index_knowledge_document(
    request: KnowledgeDocumentCreate,
    service: Annotated[KnowledgeRetrievalService, Depends(get_knowledge_service)],
) -> KnowledgeIndexResponse:
    return await service.ingest(request)


@router.post("/search", response_model=RetrievalResponse)
async def search_knowledge(
    request: RetrievalQuery,
    service: Annotated[KnowledgeRetrievalService, Depends(get_knowledge_service)],
) -> RetrievalResponse:
    return await service.search(request)
