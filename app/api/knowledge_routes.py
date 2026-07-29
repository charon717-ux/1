from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_knowledge_service
from app.schemas.retrieval import (
    KnowledgeDocumentCreate,
    KnowledgeIndexResponse,
    RetrievalQuery,
    RetrievalResponse,
)
from app.services.knowledge import KnowledgeRetrievalService

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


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
