from __future__ import annotations

import json
from uuid import UUID

from app.parsers.base import DocumentParseError
from app.parsers.registry import ParserRegistry, build_default_parser_registry
from app.repositories.documents import DocumentRepository
from app.schemas.documents import (
    DocumentAuditEvent,
    DocumentStatus,
    ExcelImportReport,
    ExcelImportRow,
    ExcelRowStatus,
    SecurityDecision,
    StoredDocument,
)
from app.schemas.domain import DataClassification
from app.security.content import ContentSecurityGateway
from app.security.malware import MalwareScanner, NoOpMalwareScanner
from app.security.uploads import FileValidationError, UploadPolicy


class DocumentProcessingError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class DocumentIngestionService:
    EXCEL_REQUIRED_FIELDS = (
        "title",
        "department_alias",
        "jurisdiction_id",
        "scenario_type",
        "business_problem",
    )

    def __init__(
        self,
        *,
        repository: DocumentRepository,
        upload_policy: UploadPolicy | None = None,
        parser_registry: ParserRegistry | None = None,
        security_gateway: ContentSecurityGateway | None = None,
        malware_scanner: MalwareScanner | None = None,
    ) -> None:
        self._repository = repository
        self._upload_policy = upload_policy or UploadPolicy()
        self._parser_registry = parser_registry or build_default_parser_registry()
        self._security_gateway = security_gateway or ContentSecurityGateway()
        self._malware_scanner = malware_scanner or NoOpMalwareScanner()

    @property
    def max_upload_bytes(self) -> int:
        return self._upload_policy.max_bytes

    async def ingest(
        self,
        *,
        filename: str,
        declared_mime: str,
        content: bytes,
        data_classification: DataClassification,
        classification_confirmed: bool,
    ) -> StoredDocument:
        if not classification_confirmed:
            raise DocumentProcessingError(
                code="CLASSIFICATION_CONFIRMATION_REQUIRED",
                message="Data classification must be explicitly confirmed",
                status_code=400,
            )
        if data_classification is DataClassification.RESTRICTED:
            raise DocumentProcessingError(
                code="DATA_CLASSIFICATION_NOT_ALLOWED",
                message="Restricted data is not allowed in this prototype",
                status_code=422,
            )

        try:
            validated = self._upload_policy.validate(
                filename=filename,
                declared_mime=declared_mime,
                content=content,
            )
            malware_result = await self._malware_scanner.scan(content)
            binary_report = self._security_gateway.evaluate(
                text="",
                data_classification=data_classification,
                malware_status=malware_result.status,
            )
            if binary_report.decision is SecurityDecision.REJECT:
                raise DocumentProcessingError(
                    code=binary_report.reason_codes[0],
                    message="Document failed the binary security precheck",
                    status_code=422,
                )
            parsed = self._parser_registry.parse(validated.filename, content)
        except (FileValidationError, DocumentParseError) as exc:
            raise DocumentProcessingError(
                code=exc.code,
                message=exc.message,
                status_code=exc.status_code,
            ) from exc

        security_report = self._security_gateway.evaluate(
            text=(
                f"{validated.filename}\n{parsed.text}\n"
                f"{json.dumps(parsed.metadata, ensure_ascii=False, sort_keys=True, default=str)}"
            ),
            data_classification=data_classification,
            malware_status=malware_result.status,
        )
        quarantined = security_report.decision is SecurityDecision.QUARANTINE
        document = StoredDocument(
            filename=f"quarantined{validated.extension}" if quarantined else validated.filename,
            extension=validated.extension,
            declared_mime=validated.declared_mime,
            detected_mime=validated.detected_mime,
            size_bytes=validated.size_bytes,
            content_hash=validated.content_hash,
            data_classification=data_classification,
            status=DocumentStatus.QUARANTINED if quarantined else DocumentStatus.PARSED,
            extracted_text=None if quarantined else parsed.text,
            parser_metadata={} if quarantined else parsed.metadata,
            security_report=security_report,
        )
        await self._repository.save(document)
        await self._record_audit(document, "upload_validated", "accepted", "Upload validated")
        await self._record_audit(document, "content_parsed", "completed", "Content parsed locally")
        await self._record_audit(
            document,
            "security_quarantined" if quarantined else "security_accepted",
            "quarantined" if quarantined else "accepted",
            "Security precheck completed",
        )
        return document

    async def get(self, document_id: UUID) -> StoredDocument:
        document = await self._repository.get(document_id)
        if document is None:
            raise DocumentProcessingError(
                code="DOCUMENT_NOT_FOUND",
                message="Document not found",
                status_code=404,
            )
        return document

    async def import_excel(
        self,
        *,
        filename: str,
        declared_mime: str,
        content: bytes,
        data_classification: DataClassification,
        classification_confirmed: bool,
    ) -> ExcelImportReport:
        if not filename.lower().endswith(".xlsx"):
            raise DocumentProcessingError(
                code="EXCEL_FILE_REQUIRED",
                message="Excel import requires an XLSX file",
                status_code=415,
            )
        document = await self.ingest(
            filename=filename,
            declared_mime=declared_mime,
            content=content,
            data_classification=data_classification,
            classification_confirmed=classification_confirmed,
        )
        if document.status is DocumentStatus.QUARANTINED:
            raise DocumentProcessingError(
                code="DOCUMENT_QUARANTINED",
                message="Excel document requires manual security review",
                status_code=422,
            )

        parsed = self._parser_registry.parse(filename, content)
        if not parsed.tables or not parsed.tables[0].rows:
            raise DocumentProcessingError(
                code="EXCEL_TEMPLATE_INVALID",
                message="Excel import template has no rows",
                status_code=422,
            )
        header = [value or "" for value in parsed.tables[0].rows[0]]
        missing_columns = [field for field in self.EXCEL_REQUIRED_FIELDS if field not in header]
        if missing_columns:
            raise DocumentProcessingError(
                code="EXCEL_TEMPLATE_INVALID",
                message="Excel import template is missing required columns",
                status_code=422,
            )

        rows: list[ExcelImportRow] = []
        for row_number, values in enumerate(parsed.tables[0].rows[1:], start=2):
            normalized_values = {
                column: values[index] if index < len(values) else None
                for index, column in enumerate(header)
                if column
            }
            if not any(value for value in normalized_values.values()):
                continue
            missing_fields = [
                field for field in self.EXCEL_REQUIRED_FIELDS if not normalized_values.get(field)
            ]
            rows.append(
                ExcelImportRow(
                    row_number=row_number,
                    status=(
                        ExcelRowStatus.NEEDS_CLARIFICATION
                        if missing_fields
                        else ExcelRowStatus.ACCEPTED
                    ),
                    values=normalized_values,
                    missing_fields=missing_fields,
                )
            )

        return ExcelImportReport(
            document_id=document.document_id,
            total_rows=len(rows),
            accepted_rows=sum(row.status is ExcelRowStatus.ACCEPTED for row in rows),
            needs_clarification_rows=sum(
                row.status is ExcelRowStatus.NEEDS_CLARIFICATION for row in rows
            ),
            failed_rows=sum(row.status is ExcelRowStatus.FAILED for row in rows),
            requirements_created=0,
            rows=rows,
        )

    async def _record_audit(
        self,
        document: StoredDocument,
        event_type: str,
        outcome: str,
        summary: str,
    ) -> None:
        await self._repository.add_audit_event(
            DocumentAuditEvent(
                document_id=document.document_id,
                event_type=event_type,
                outcome=outcome,
                summary=summary,
            )
        )
