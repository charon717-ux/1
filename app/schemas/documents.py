from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.domain import DataClassification


def utc_now() -> datetime:
    return datetime.now(UTC)


class DocumentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentStatus(StrEnum):
    PARSED = "parsed"
    QUARANTINED = "quarantined"
    REJECTED = "rejected"
    PARSE_FAILED = "parse_failed"


class SecurityDecision(StrEnum):
    ACCEPT = "accept"
    QUARANTINE = "quarantine"
    REJECT = "reject"


class SensitiveFinding(DocumentModel):
    kind: Literal["phone", "id_number", "api_key"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    masked_value: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_offsets(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class InjectionSignal(DocumentModel):
    signal_code: str = Field(min_length=1, max_length=64)
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class SecurityReport(DocumentModel):
    decision: SecurityDecision
    reason_codes: list[str] = Field(default_factory=list)
    sensitive_findings: list[SensitiveFinding] = Field(default_factory=list)
    injection_signals: list[InjectionSignal] = Field(default_factory=list)
    malware_status: Literal["clean", "detected", "not_configured", "error"]
    warnings: list[str] = Field(default_factory=list)


class ParsedTable(DocumentModel):
    name: str = Field(min_length=1, max_length=128)
    rows: list[list[str | None]] = Field(default_factory=list)


class ParsedPage(DocumentModel):
    """A page's character span within the concatenated document text.

    ``start_char``/``end_char`` are offsets into ``ParsedDocument.text`` so a
    later chunk can recover its 1-based ``page_start``/``page_end`` without
    re-parsing. PDFs must populate this; non-PDF formats may leave it empty and
    use ``section``/``paragraph``/``character_range`` locators instead.
    """

    page_number: int = Field(ge=1)
    start_char: int = Field(ge=0)
    end_char: int = Field(ge=0)
    text: str = Field(default="")


class ParsedDocument(DocumentModel):
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    tables: list[ParsedTable] = Field(default_factory=list)
    pages: list[ParsedPage] = Field(default_factory=list)


class ValidatedUpload(DocumentModel):
    filename: str
    extension: str
    declared_mime: str
    detected_mime: str
    size_bytes: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class StoredDocument(DocumentModel):
    document_id: UUID = Field(default_factory=uuid4)
    filename: str
    extension: str
    declared_mime: str
    detected_mime: str
    size_bytes: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    data_classification: DataClassification
    status: DocumentStatus
    extracted_text: str | None = None
    parser_metadata: dict[str, Any] = Field(default_factory=dict)
    security_report: SecurityReport
    created_at: datetime = Field(default_factory=utc_now)
    retention_until: datetime = Field(default_factory=lambda: utc_now() + timedelta(days=30))
    deleted_at: datetime | None = None


class DocumentAuditEvent(DocumentModel):
    event_id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    event_type: str = Field(min_length=1, max_length=64)
    outcome: str = Field(min_length=1, max_length=32)
    summary: str = Field(min_length=1, max_length=256)
    created_at: datetime = Field(default_factory=utc_now)


class DocumentResponse(DocumentModel):
    document_id: UUID
    filename: str
    extension: str
    declared_mime: str
    detected_mime: str
    size_bytes: int
    content_hash: str
    data_classification: DataClassification
    status: DocumentStatus
    text_preview: str | None
    parser_metadata: dict[str, Any]
    security_report: SecurityReport
    created_at: datetime
    retention_until: datetime

    @classmethod
    def from_record(cls, record: StoredDocument) -> DocumentResponse:
        preview = record.extracted_text[:500] if record.extracted_text is not None else None
        return cls(
            document_id=record.document_id,
            filename=record.filename,
            extension=record.extension,
            declared_mime=record.declared_mime,
            detected_mime=record.detected_mime,
            size_bytes=record.size_bytes,
            content_hash=record.content_hash,
            data_classification=record.data_classification,
            status=record.status,
            text_preview=preview,
            parser_metadata=record.parser_metadata,
            security_report=record.security_report,
            created_at=record.created_at,
            retention_until=record.retention_until,
        )


class ExcelRowStatus(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_CLARIFICATION = "needs_clarification"
    FAILED = "failed"


class ExcelImportRow(DocumentModel):
    row_number: int = Field(ge=2)
    status: ExcelRowStatus
    values: dict[str, str | None] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ExcelImportReport(DocumentModel):
    document_id: UUID
    total_rows: int = Field(ge=0)
    accepted_rows: int = Field(ge=0)
    needs_clarification_rows: int = Field(ge=0)
    failed_rows: int = Field(ge=0)
    requirements_created: int = Field(default=0, ge=0)
    rows: list[ExcelImportRow] = Field(default_factory=list)
