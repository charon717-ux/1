from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_document_service
from app.config import Settings
from app.main import create_app
from app.repositories.documents import InMemoryDocumentRepository
from app.services.document_ingestion import DocumentIngestionService
from tests.helpers.documents import make_xlsx


@pytest.fixture
async def document_client() -> AsyncIterator[AsyncClient]:
    service = DocumentIngestionService(repository=InMemoryDocumentRepository())
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_document_service] = lambda: service
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client


@pytest.mark.asyncio
async def test_upload_and_get_safe_document(document_client: AsyncClient) -> None:
    response = await document_client.post(
        "/api/documents/upload",
        data={"data_classification": "synthetic", "classification_confirmed": "true"},
        files={"file": ("note.txt", "河道巡查合成需求".encode(), "text/plain")},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "parsed"
    assert "河道巡查" in payload["text_preview"]

    fetched = await document_client.get(f"/api/documents/{payload['document_id']}")
    assert fetched.status_code == 200
    assert fetched.json() == payload


@pytest.mark.asyncio
async def test_sensitive_upload_is_quarantined_without_echo(document_client: AsyncClient) -> None:
    raw_phone = "13800138000"
    response = await document_client.post(
        "/api/documents/upload",
        data={"data_classification": "synthetic", "classification_confirmed": "true"},
        files={"file": ("note.txt", f"联系电话 {raw_phone}".encode(), "text/plain")},
    )

    assert response.status_code == 202
    assert response.json()["status"] == "quarantined"
    assert response.json()["text_preview"] is None
    assert raw_phone not in response.text


@pytest.mark.asyncio
async def test_upload_error_and_missing_document_use_stable_error_shape(
    document_client: AsyncClient,
) -> None:
    invalid = await document_client.post(
        "/api/documents/upload",
        data={"data_classification": "synthetic", "classification_confirmed": "true"},
        files={"file": ("note.exe", b"MZ", "application/octet-stream")},
    )
    missing = await document_client.get(f"/api/documents/{uuid4()}")

    assert invalid.status_code == 415
    assert invalid.json()["error"]["code"] == "FILE_EXTENSION_NOT_ALLOWED"
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "DOCUMENT_NOT_FOUND", "message": "Document not found"}
    }


@pytest.mark.asyncio
async def test_excel_import_endpoint_returns_validation_report(
    document_client: AsyncClient,
) -> None:
    workbook = make_xlsx(
        [
            [
                "title",
                "department_alias",
                "jurisdiction_id",
                "scenario_type",
                "business_problem",
            ],
            ["河道巡查", "水务部门", "region-a", "urban_governance", "覆盖不足"],
        ]
    )
    response = await document_client.post(
        "/api/imports/excel",
        data={"data_classification": "synthetic", "classification_confirmed": "true"},
        files={
            "file": (
                "requirements.xlsx",
                workbook,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["accepted_rows"] == 1
    assert response.json()["requirements_created"] == 0
