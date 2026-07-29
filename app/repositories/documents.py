from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DocumentAuditEventRecord, UploadedDocumentRecord
from app.schemas.documents import (
    DocumentAuditEvent,
    DocumentStatus,
    SecurityReport,
    StoredDocument,
)
from app.schemas.domain import DataClassification


class DocumentRepository(Protocol):
    async def save(self, document: StoredDocument) -> None: ...

    async def get(self, document_id: UUID) -> StoredDocument | None: ...

    async def add_audit_event(self, event: DocumentAuditEvent) -> None: ...


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self.documents: dict[UUID, StoredDocument] = {}
        self.audit_events: list[DocumentAuditEvent] = []

    async def save(self, document: StoredDocument) -> None:
        self.documents[document.document_id] = document.model_copy(deep=True)

    async def get(self, document_id: UUID) -> StoredDocument | None:
        document = self.documents.get(document_id)
        return document.model_copy(deep=True) if document is not None else None

    async def add_audit_event(self, event: DocumentAuditEvent) -> None:
        self.audit_events.append(event.model_copy(deep=True))


class SqlAlchemyDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, document: StoredDocument) -> None:
        self._session.add(
            UploadedDocumentRecord(
                document_id=document.document_id,
                filename=document.filename,
                extension=document.extension,
                declared_mime=document.declared_mime,
                detected_mime=document.detected_mime,
                size_bytes=document.size_bytes,
                content_hash=document.content_hash,
                data_classification=document.data_classification.value,
                status=document.status.value,
                extracted_text=document.extracted_text,
                parser_metadata=document.parser_metadata,
                security_report=document.security_report.model_dump(mode="json"),
                created_at=document.created_at,
                retention_until=document.retention_until,
                deleted_at=document.deleted_at,
            )
        )
        await self._session.flush()

    async def get(self, document_id: UUID) -> StoredDocument | None:
        record = await self._session.get(UploadedDocumentRecord, document_id)
        if record is None:
            return None
        return StoredDocument(
            document_id=record.document_id,
            filename=record.filename,
            extension=record.extension,
            declared_mime=record.declared_mime,
            detected_mime=record.detected_mime,
            size_bytes=record.size_bytes,
            content_hash=record.content_hash,
            data_classification=DataClassification(record.data_classification),
            status=DocumentStatus(record.status),
            extracted_text=record.extracted_text,
            parser_metadata=record.parser_metadata,
            security_report=SecurityReport.model_validate(record.security_report),
            created_at=record.created_at,
            retention_until=record.retention_until,
            deleted_at=record.deleted_at,
        )

    async def add_audit_event(self, event: DocumentAuditEvent) -> None:
        self._session.add(
            DocumentAuditEventRecord(
                event_id=event.event_id,
                document_id=event.document_id,
                event_type=event.event_type,
                outcome=event.outcome,
                summary=event.summary,
                created_at=event.created_at,
            )
        )
        await self._session.flush()
