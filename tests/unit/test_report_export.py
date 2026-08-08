"""P1-2 report export: deterministic Word/Excel rendering + route.

Covers:
* render_docx: a valid .docx is produced with the expected sections, Chinese
  labels, and the honesty footer.
* render_xlsx: a valid .xlsx is produced with the expected sheets and rows.
* label fallback: unknown enum values fall back to the raw string (honesty).
* provider: the in-memory requirement provider resolves seeded requirements.
* route: POST /api/reports/export returns a file with the right media type.

All offline, no paid APIs, nothing fabricated.
"""

from __future__ import annotations

import asyncio
from io import BytesIO
from uuid import UUID

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api.report_routes import get_report_requirement_provider
from app.api.report_routes import router as report_router
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.report_export import (
    ReportEvidence,
    ReportEvidenceReview,
    ReportExportRequest,
    ReportRelation,
)
from app.services.relation_report_provider import build_in_memory_report_provider
from app.services.report_export import render_docx, render_xlsx
from tests.helpers.agents import complete_requirement

_REQ_A = "00000000-0000-0000-0000-000000008001"
_REQ_B = "00000000-0000-0000-0000-000000008002"


def _sample_request() -> ReportExportRequest:
    return ReportExportRequest(
        analysis_id="a1b2c3d4",
        analyzed_at="2026-08-08T12:00:00Z",
        final_status="completed",
        requirement_ids=[_REQ_A, _REQ_B],
        notes=["确定性规则命中 1 条冲突。"],
        engine_versions={"deterministic_rules": "2.0.0"},
        relations=[
            ReportRelation(
                relation_type="spatial_conflict",
                requirement_ids=[_REQ_A, _REQ_B],
                explanation="两任务作业空域重叠。",
                severity="high",
                confidence=0.95,
                judgment_source="rule",
                evidence_values=["A区河道段"],
            )
        ],
        issues=[],
        coordination_suggestions=[],
        policy_evidence=[
            ReportEvidence(
                evidence_id="ev-1",
                title="济南市促进低空经济高质量发展若干规定",
                document_number="济南市人民政府令第302号",
                excerpt="……飞行活动应当依法申报……",
                applicability_status="applicable",
                applicability_reasons=["济南市行政区域"],
                effective_from="2026-03-01",
                locator="P3",
            )
        ],
        evidence_review=ReportEvidenceReview(applicable=1, uncertain=0, rejected=0),
    )


def test_render_docx_contains_key_sections() -> None:
    content = render_docx(_sample_request(), {})
    doc = Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
    assert "低空场景需求分析报告" in text
    assert "a1b2c3d4" in text
    assert "最终状态：分析完成" in text
    assert "空间冲突" in text
    assert "济南市促进低空经济高质量发展若干规定" in text
    assert "声明：本报告" in text


def test_render_docx_table_lists_requirement_ids() -> None:
    content = render_docx(_sample_request(), {})
    doc = Document(BytesIO(content))
    assert doc.tables
    # First table = requirement list; header row + 2 requirement rows.
    assert len(doc.tables[0].rows) == 3
    assert doc.tables[0].rows[1].cells[0].text == _REQ_A


def test_render_xlsx_has_sheets_and_rows() -> None:
    content = render_xlsx(_sample_request(), {})
    workbook = load_workbook(BytesIO(content))
    assert workbook.sheetnames == ["分析概要", "需求清单", "冲突与依赖", "政策证据"]
    requirements_sheet = workbook["需求清单"]
    assert requirements_sheet.max_row == 3  # header + 2
    # Not seeded -> text blank, never a guessed title.
    assert requirements_sheet.cell(2, 2).value == "（未获取到正文）"
    evidence_sheet = workbook["政策证据"]
    assert evidence_sheet.cell(2, 1).value == "济南市促进低空经济高质量发展若干规定"
    assert evidence_sheet.cell(2, 4).value == "适用"


def test_label_falls_back_to_raw_unknown_status() -> None:
    request = _sample_request().model_copy(update={"final_status": "mystery_status"})
    content = render_docx(request, {})
    doc = Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
    assert "mystery_status" in text
    assert "分析完成" not in text


def test_in_memory_provider_resolves_seeded_requirement() -> None:
    repository = InMemoryRequirementRepository()
    asyncio.run(repository.save(complete_requirement(requirement_id=UUID(_REQ_A))))

    provider = build_in_memory_report_provider(repository)
    resolved = asyncio.run(provider.resolve([_REQ_A, _REQ_B]))
    assert resolved[_REQ_A].title == "A区河道巡查需求"
    assert resolved[_REQ_A].description == "人工巡查覆盖不足，异常发现不及时"
    # Unseeded id stays listed with blank text -- never guessed.
    assert resolved[_REQ_B].title == ""


def _route_app() -> FastAPI:
    repository = InMemoryRequirementRepository()
    asyncio.run(repository.save(complete_requirement(requirement_id=UUID(_REQ_A))))
    app = FastAPI()
    app.include_router(report_router)
    app.dependency_overrides[get_report_requirement_provider] = lambda: (
        build_in_memory_report_provider(repository)
    )
    return app


def test_route_export_docx_returns_file() -> None:
    client = TestClient(_route_app())
    response = client.post("/api/reports/export?format=docx", json=_sample_request().model_dump())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert "attachment" in response.headers["content-disposition"]
    assert response.content[:2] == b"PK"  # docx is a zip container


def test_route_export_xlsx_returns_file() -> None:
    client = TestClient(_route_app())
    response = client.post("/api/reports/export?format=xlsx", json=_sample_request().model_dump())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert response.content[:2] == b"PK"


def test_route_export_with_seeded_requirement_text() -> None:
    client = TestClient(_route_app())
    response = client.post("/api/reports/export?format=xlsx", json=_sample_request().model_dump())
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content))
    requirements_sheet = workbook["需求清单"]
    # The seeded requirement title must surface in the exported file.
    assert requirements_sheet.cell(2, 2).value == "A区河道巡查需求"
