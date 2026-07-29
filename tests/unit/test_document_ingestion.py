from __future__ import annotations

import pytest

from app.repositories.documents import InMemoryDocumentRepository
from app.schemas.documents import DocumentStatus
from app.schemas.domain import DataClassification
from app.services.document_ingestion import DocumentIngestionService, DocumentProcessingError


@pytest.mark.asyncio
async def test_ingestion_parses_and_audits_safe_text_without_storing_original_file() -> None:
    repository = InMemoryDocumentRepository()
    service = DocumentIngestionService(repository=repository)

    document = await service.ingest(
        filename="公开需求.txt",
        declared_mime="text/plain",
        content="河道巡查需要明确频率和交付物。".encode(),
        data_classification=DataClassification.SYNTHETIC,
        classification_confirmed=True,
    )

    assert document.status is DocumentStatus.PARSED
    assert "明确频率" in (document.extracted_text or "")
    assert document.content_hash
    assert not hasattr(document, "original_file")
    assert [event.event_type for event in repository.audit_events] == [
        "upload_validated",
        "content_parsed",
        "security_accepted",
    ]


@pytest.mark.asyncio
async def test_ingestion_quarantines_sensitive_content_and_discards_text() -> None:
    repository = InMemoryDocumentRepository()
    service = DocumentIngestionService(repository=repository)
    raw_phone = "13800138000"

    document = await service.ingest(
        filename=f"联系人-{raw_phone}.txt",
        declared_mime="text/plain",
        content=f"联系电话 {raw_phone}".encode(),
        data_classification=DataClassification.SYNTHETIC,
        classification_confirmed=True,
    )
    serialized_repository = repr(repository.documents) + repr(repository.audit_events)

    assert document.status is DocumentStatus.QUARANTINED
    assert document.extracted_text is None
    assert document.filename == "quarantined.txt"
    assert raw_phone not in serialized_repository


@pytest.mark.asyncio
async def test_quarantined_spreadsheet_discards_sensitive_sheet_metadata() -> None:
    from tests.helpers.documents import make_xlsx

    repository = InMemoryDocumentRepository()
    service = DocumentIngestionService(repository=repository)
    raw_phone = "13800138000"

    document = await service.ingest(
        filename="需求.xlsx",
        declared_mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        content=make_xlsx([["合成需求"]], sheet_name=raw_phone),
        data_classification=DataClassification.SYNTHETIC,
        classification_confirmed=True,
    )

    assert document.status is DocumentStatus.QUARANTINED
    assert document.parser_metadata == {}
    assert raw_phone not in repr(repository.documents)


@pytest.mark.asyncio
async def test_ingestion_requires_explicit_classification_confirmation() -> None:
    repository = InMemoryDocumentRepository()
    service = DocumentIngestionService(repository=repository)

    with pytest.raises(DocumentProcessingError) as exc_info:
        await service.ingest(
            filename="note.txt",
            declared_mime="text/plain",
            content=b"synthetic content",
            data_classification=DataClassification.SYNTHETIC,
            classification_confirmed=False,
        )

    assert exc_info.value.code == "CLASSIFICATION_CONFIRMATION_REQUIRED"
    assert repository.documents == {}


@pytest.mark.asyncio
async def test_excel_import_returns_row_level_report_without_creating_requirements() -> None:
    repository = InMemoryDocumentRepository()
    service = DocumentIngestionService(repository=repository)

    from tests.helpers.documents import make_xlsx

    report = await service.import_excel(
        filename="需求导入.xlsx",
        declared_mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        content=make_xlsx(
            [
                [
                    "title",
                    "department_alias",
                    "jurisdiction_id",
                    "scenario_type",
                    "business_problem",
                ],
                ["河道巡查", "水务部门", "region-a", "urban_governance", "覆盖不足"],
                ["缺少区域", "应急部门", None, "emergency", "信息不完整"],
            ]
        ),
        data_classification=DataClassification.SYNTHETIC,
        classification_confirmed=True,
    )

    assert report.total_rows == 2
    assert report.accepted_rows == 1
    assert report.needs_clarification_rows == 1
    assert report.failed_rows == 0
    assert report.rows[1].missing_fields == ["jurisdiction_id"]
    assert report.requirements_created == 0
