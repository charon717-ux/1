from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.api.dependencies import get_document_service
from app.schemas.documents import DocumentResponse, DocumentStatus, ExcelImportReport
from app.schemas.domain import DataClassification
from app.services.document_ingestion import DocumentIngestionService

router = APIRouter(prefix="/api", tags=["documents"])


@router.post(
    "/documents/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    response: Response,
    file: Annotated[UploadFile, File()],
    data_classification: Annotated[DataClassification, Form()],
    classification_confirmed: Annotated[bool, Form()],
    service: Annotated[DocumentIngestionService, Depends(get_document_service)],
) -> DocumentResponse:
    try:
        content = await file.read(service.max_upload_bytes + 1)
    finally:
        await file.close()
    document = await service.ingest(
        filename=file.filename or "document",
        declared_mime=file.content_type or "",
        content=content,
        data_classification=data_classification,
        classification_confirmed=classification_confirmed,
    )
    if document.status is DocumentStatus.QUARANTINED:
        response.status_code = status.HTTP_202_ACCEPTED
    return DocumentResponse.from_record(document)


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: UUID,
    service: Annotated[DocumentIngestionService, Depends(get_document_service)],
) -> DocumentResponse:
    return DocumentResponse.from_record(await service.get(document_id))


@router.post("/imports/excel", response_model=ExcelImportReport)
async def import_excel(
    file: Annotated[UploadFile, File()],
    data_classification: Annotated[DataClassification, Form()],
    classification_confirmed: Annotated[bool, Form()],
    service: Annotated[DocumentIngestionService, Depends(get_document_service)],
) -> ExcelImportReport:
    try:
        content = await file.read(service.max_upload_bytes + 1)
    finally:
        await file.close()
    return await service.import_excel(
        filename=file.filename or "document.xlsx",
        declared_mime=file.content_type or "",
        content=content,
        data_classification=data_classification,
        classification_confirmed=classification_confirmed,
    )
