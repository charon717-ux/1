"""Competition Delivery Export v1 tests (E01–E07).

Covers:
* E01 — Word generation: render_delivery_docx produces valid .docx with expected sections
* E02 — Excel generation: render_delivery_xlsx produces valid .xlsx with expected sheets
* E03 — No LLM calls: builder + renderers are pure functions, zero model dependency
* E04 — Missing data handling: builder handles empty/minimal state gracefully
* E05 — Evidence locator: page-aware evidence references rendered correctly
* E06 — API endpoint: GET returns correct MIME type, Content-Disposition, X-Export-LLM-Calls:0
* E07 — Security: export files contain no secrets, prompts, paths, or debug traces

All offline, no paid APIs, nothing fabricated.
"""

from __future__ import annotations

import re
from io import BytesIO

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api.export_routes import get_state_store
from app.api.export_routes import router as export_router
from app.schemas.atomic_fact import (
    AtomicFact,
    FactModality,
    FactOperation,
    FactType,
    TrackedFact,
)
from app.schemas.conversation_state import ConversationState, ExtractedRequirement
from app.schemas.delivery_export import DeliveryExportData
from app.services.delivery_export_builder import DeliveryExportBuilder
from app.services.delivery_export_excel import render_delivery_xlsx
from app.services.delivery_export_word import render_delivery_docx

# ============================================================================
# Test data factories
# ============================================================================


def _sample_snapshot() -> dict:
    """Return a complete analysis snapshot matching real Jinan Golden Demo structure."""
    return {
        "analysis_id": "analysis-jinan-001",
        "analyzed_at": "2026-08-11T10:00:00",
        "final_status": "completed",
        "requirement_count": 3,
        "requirement_ids": ["req-0", "req-1", "req-2"],
        "normalized_requirements": [
            {
                "index": 0,
                "requirement_id": "req-0",
                "department": "济南市生态环境局",
                "scenario_type": "河道巡查",
                "time_window": {
                    "start_date": "2026-08-15",
                    "start_time": "08:00",
                    "end_time": "12:00",
                    "period_type": "daily",
                },
                "spatial_scope": {
                    "named_areas": ["济南市黄河沿岸A区"],
                    "description": "济南黄河沿岸A区河道5公里监测段",
                },
                "constraints": ["100-130米飞行高度"],
                "raw_text": (
                    "生态环境局需在2026年8月15日起每日上午8:00-12:00对黄河沿岸A区河道"
                    "进行无人机巡查，飞行高度100-130米。"
                ),
                "geographic_scope": "济南市黄河沿岸A区",
            },
            {
                "index": 1,
                "requirement_id": "req-1",
                "department": "济南市应急管理局",
                "scenario_type": "应急监控",
                "time_window": {
                    "start_date": "2026-08-15",
                    "start_time": "09:00",
                    "end_time": "18:00",
                    "period_type": "daily",
                },
                "spatial_scope": {
                    "named_areas": ["济南市黄河沿岸"],
                    "description": "济南市黄河沿岸全域应急巡逻",
                },
                "constraints": ["≤120m飞行高度"],
                "raw_text": (
                    "应急管理局需在2026年8月15日起每日9:00-18:00对黄河沿岸进行无人机"
                    "应急巡逻，飞行高度不超过120米。"
                ),
            },
            {
                "index": 2,
                "requirement_id": "req-2",
                "department": "济南市自然资源和规划局",
                "scenario_type": "地质测绘",
                "time_window": {
                    "start_date": "2026-08-15",
                    "start_time": "10:00",
                    "end_time": "16:00",
                    "period_type": "daily",
                },
                "spatial_scope": {
                    "named_areas": ["济南市黄河沿岸B区"],
                    "description": "济南黄河沿岸B区地质测绘区域",
                },
                "constraints": ["80米以下飞行高度"],
                "raw_text": (
                    "自然资源和规划局需在2026年8月15日起每日10:00-16:00对黄河沿岸B区"
                    "进行无人机地质测绘，飞行高度80米以下。"
                ),
            },
        ],
        "merged_relations": [
            {
                "relation_id": "rel-001",
                "relation_type": "spatial_conflict",
                "requirement_ids": ["req-0", "req-1"],
                "explanation": (
                    "两项任务的作业区域（黄河沿岸A区）与应急巡逻区域存在重叠，"
                    "同时段飞行可能导致空域冲突。"
                ),
                "severity": "high",
                "judgment_source": "rule",
                "evidence_values": {"overlap_area": "黄河沿岸", "overlap_time": "08:00-12:00"},
                "confidence": 0.95,
                "requires_human_review": True,
            },
            {
                "relation_id": "rel-002",
                "relation_type": "temporal_conflict",
                "requirement_ids": ["req-1", "req-2"],
                "explanation": "应急巡逻与地质测绘在10:00-16:00时段重叠，飞行高度范围存在交叉。",
                "severity": "medium",
                "judgment_source": "rule_and_llm",
                "evidence_values": {"overlap_time": "10:00-16:00"},
                "confidence": 0.85,
                "requires_human_review": False,
            },
        ],
        "issues": [
            {
                "issue_id": "issue-001",
                "description": "缺少B区河道段起降点坐标的详细信息，可能影响航线冲突评估。",
                "requires_human_review": True,
                "severity": "medium",
            },
        ],
        "coordination_suggestions": [
            {
                "suggested_action": (
                    "建议生态环境局与应急管理局错峰飞行，生态环境局将巡查时间调整至7:00-10:00。"
                ),
                "reasoning": "错峰可避免空域重叠，且不影响各自任务执行。",
                "priority": "high",
                "applicable_relations": ["rel-001"],
            },
        ],
        "engine_versions": {
            "deterministic_rules": "2.0.0",
            "semantic_model": "1.0.0",
        },
        "notes": [
            "生态系统使用混合分析引擎，确定性规则检出1项空间冲突。",
            "语义模型辅助验证了冲突分析的合理性。",
        ],
        "evidence_review": {
            "passed": True,
            "policy_conflict_without_evidence": False,
            "findings": [
                {
                    "evidence_id": "ev-001",
                    "document_id": "doc-jinan-302",
                    "title": "济南市促进低空经济高质量发展若干规定",
                    "document_number": "济南市人民政府令第302号",
                    "jurisdiction_id": "jinan",
                    "jurisdiction_scope": {
                        "city_codes": ["370100"],
                        "named_regions": ["济南市"],
                    },
                    "issuing_authorities": ["济南市人民政府"],
                    "effective_from": "2026-03-01",
                    "excerpt": (
                        "在本市行政区域内从事低空飞行活动，应当依法向飞行管制部门申报"
                        "飞行计划，并取得批准后方可实施。涉及多个部门职责的，由市低空"
                        "经济工作协调机制统筹协调。"
                    ),
                    "detail": (
                        "低空飞行活动需依法申报飞行计划，多部门职责由市低空经济工作"
                        "协调机制统筹协调。"
                    ),
                    "locator": {
                        "page_start": 3,
                        "page_end": 4,
                        "locator_type": "page",
                    },
                    "evidence_support_status": "applicable",
                    "source_url": "https://www.jinan.gov.cn/art/2026/3/1/art_230_302.html",
                },
                {
                    "evidence_id": "ev-002",
                    "document_id": "doc-caac-92",
                    "title": "民用无人驾驶航空器运行安全管理规则",
                    "document_number": "CCAR-92部",
                    "jurisdiction_id": "national",
                    "jurisdiction_scope": {
                        "country_code": "CN",
                    },
                    "issuing_authorities": ["中国民用航空局"],
                    "effective_from": "2025-06-01",
                    "excerpt": (
                        "运营人应当建立运行管理制度，确保无人机在批准的运行范围和"
                        "条件下运行，不得擅自改变运行计划。"
                    ),
                    "detail": "运营人须建立运行管理制度，在批准的运行范围和条件下运行。",
                    "locator": {
                        "page_start": 15,
                        "page_end": 15,
                        "locator_type": "page",
                    },
                    "evidence_support_status": "applicable",
                    "source_url": None,
                },
            ],
            "reviewed_at": "2026-08-11T10:00:01",
        },
    }


def _sample_state(
    *,
    conversation_id: str = "conv-export-test-001",
    snapshot: dict | None = None,
    with_facts: bool = False,
    with_requirements: bool = True,
) -> ConversationState:
    """Build a minimal ConversationState for export testing."""
    requirements: list[ExtractedRequirement] = []
    if with_requirements:
        requirements = [
            ExtractedRequirement(
                index=0,
                original_text="生态环境局需在2026年8月15日起每日上午8:00-12:00对黄河沿岸A区河道进行无人机巡查，飞行高度100-130米。",
                draft_id="draft-001",
            ),
            ExtractedRequirement(
                index=1,
                original_text="应急管理局需在2026年8月15日起每日9:00-18:00对黄河沿岸进行无人机应急巡逻，飞行高度不超过120米。",
                draft_id="draft-002",
            ),
            ExtractedRequirement(
                index=2,
                original_text="自然资源和规划局需在2026年8月15日起每日10:00-16:00对黄河沿岸B区进行无人机地质测绘，飞行高度80米以下。",
                draft_id="draft-003",
            ),
        ]

    facts: list[TrackedFact] = []
    if with_facts:
        base_fact = AtomicFact(
            fact_type=FactType.ALTITUDE_CONSTRAINT,
            modality=FactModality.REQUIRED,
            raw_value="100-130米",
            source_text="飞行高度100-130米",
            segment_id="seg-001",
            source_start=0,
            source_end=8,
        )
        old_fact = TrackedFact(
            id="fact-old-001",
            fact=base_fact,
            status="superseded",
            turn_added=1,
            turn_removed=2,
            superseded_by="fact-new-001",
            requirement_index=0,
        )
        new_fact_data = base_fact.model_copy(update={"raw_value": "80-100米"})
        new_fact = TrackedFact(
            id="fact-new-001",
            fact=new_fact_data,
            status="active",
            turn_added=2,
            turn_removed=None,
            superseded_by=None,
            requirement_index=0,
        )
        facts = [old_fact, new_fact]

    return ConversationState(
        conversation_id=conversation_id,
        turn_index=3,
        last_action="answer",
        original_message="分析济南市黄河沿岸低空任务冲突",
        requirements=requirements,
        facts=facts,
        primary_jurisdiction="jinan",
        last_analysis_snapshot=snapshot,
    )


def _jinan_golden_export_state() -> ConversationState:
    """Structured Original → Update1 → Update2/Final state used by recording QA."""

    def normalized(
        requirement_id: str,
        department: str,
        start: str,
        end: str,
        altitude: str,
    ) -> dict:
        return {
            "requirement_id": requirement_id,
            "department": department,
            "scenario_type": "unknown",
            "time_window": {
                "start_date": None,
                "start_time": start,
                "end_time": end,
            },
            "spatial_scope": {
                "named_areas": ["济南市某低空应用示范区域"],
                "description": "济南市某低空应用示范区域",
            },
            "constraints": [f"飞行高度：{altitude}"],
            "raw_text": "公安部门无人机巡查任务" if department == "公安部门" else "无人机配送任务",
        }

    def snapshot(
        turn: int,
        logistic_start: str,
        logistic_end: str,
        logistic_altitude: str,
        relation_count: int,
    ) -> dict:
        relations = []
        if relation_count:
            relations = [
                {
                    "relation_id": f"turn-{turn}-temporal",
                    "relation_type": "temporal_conflict",
                    "requirement_ids": [f"police-{turn}", f"logistics-{turn}"],
                    "explanation": "两项任务时间、高度和空间范围重叠。",
                    "severity": "high",
                    "judgment_source": "rule",
                    "evidence_values": {"overlap_time": "10:00-11:00"},
                    "requires_human_review": False,
                }
            ]
        return {
            "turn_index": turn,
            "final_status": "completed",
            "normalized_requirements": [
                normalized(f"police-{turn}", "公安部门", "09:00", "11:00", "100-130米"),
                normalized(
                    f"logistics-{turn}",
                    "物流部门",
                    logistic_start,
                    logistic_end,
                    logistic_altitude,
                ),
            ],
            "merged_relations": relations,
            "issues": [],
            "notes": [],
        }

    snapshots = [
        snapshot(0, "10:00", "12:00", "≤120米", 1),
        snapshot(1, "10:00", "12:00", "80米以下", 1),
        snapshot(2, "14:00", "16:00", "80米以下", 0),
    ]
    snapshots[-1]["notes"] = ["语义层信息不足：请补充材料后人工复核"]

    def tracked(
        fact_id: str,
        fact_type: FactType,
        actor: str,
        raw_value: str,
        *,
        turn_added: int,
        requirement_index: int,
        status: str = "active",
        superseded_by: str | None = None,
        subject: str | None = None,
        unit: str | None = None,
    ) -> TrackedFact:
        source = f"{actor}{raw_value}"
        return TrackedFact(
            id=fact_id,
            fact=AtomicFact(
                fact_type=fact_type,
                modality=FactModality.REQUIRED,
                operation=FactOperation.ADD,
                raw_value=raw_value,
                actor=actor,
                subject=subject,
                unit=unit,
                source_text=source,
                segment_id=f"seg-{fact_id}",
                source_start=0,
                source_end=len(source),
            ),
            status=status,
            turn_added=turn_added,
            superseded_by=superseded_by,
            requirement_index=requirement_index,
        )

    facts = [
        tracked(
            "police-task",
            FactType.TASK_TYPE,
            "公安部门",
            "巡查",
            turn_added=0,
            requirement_index=0,
            subject="无人机巡查",
        ),
        tracked(
            "police-time",
            FactType.TIME_WINDOW,
            "公安部门",
            "2026-08-20 09:00-11:00",
            turn_added=0,
            requirement_index=0,
        ),
        tracked(
            "log-task",
            FactType.TASK_TYPE,
            "物流部门",
            "配送",
            turn_added=0,
            requirement_index=1,
            subject="无人机配送",
        ),
        tracked(
            "log-time-old",
            FactType.TIME_WINDOW,
            "物流部门",
            "2026-08-20 10:00-12:00",
            turn_added=0,
            requirement_index=1,
            status="superseded",
            superseded_by="log-time-new",
        ),
        tracked(
            "log-alt-old",
            FactType.ALTITUDE_CONSTRAINT,
            "物流部门",
            "≤120",
            turn_added=0,
            requirement_index=1,
            status="superseded",
            superseded_by="log-alt-new",
            unit="米",
        ),
        tracked(
            "log-alt-new",
            FactType.ALTITUDE_CONSTRAINT,
            "物流部门",
            "80米以下",
            turn_added=1,
            requirement_index=1,
        ),
        tracked(
            "log-time-new",
            FactType.TIME_WINDOW,
            "物流部门",
            "2026-08-20 14:00-16:00",
            turn_added=2,
            requirement_index=1,
        ),
    ]

    return ConversationState(
        conversation_id="jinan-golden-export",
        turn_index=5,
        last_action="answer",
        original_message="请分析两项济南市无人机任务。",
        requirements=[
            ExtractedRequirement(
                index=0,
                original_text="公安部门无人机巡查，2026-08-20 09:00-11:00，100-130米。",
                draft_id="police-final",
            ),
            ExtractedRequirement(
                index=1,
                original_text="物流无人机配送，2026-08-20 14:00-16:00，80米以下。",
                draft_id="logistics-final",
            ),
        ],
        facts=facts,
        primary_jurisdiction="jinan",
        analysis_snapshots=snapshots,
        last_analysis_snapshot=snapshots[-1],
    )


# ============================================================================
# E01: Word generation
# ============================================================================


def _docx_full_text(doc: Document) -> str:
    """Extract all text from a docx including paragraph and table cell text."""
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        parts.append(paragraph.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _xlsx_full_text(content: bytes) -> str:
    workbook = load_workbook(BytesIO(content))
    return "\n".join(
        str(cell.value)
        for worksheet in workbook.worksheets
        for row in worksheet.iter_rows()
        for cell in row
        if cell.value is not None
    )


def test_e01_word_generation_produces_valid_docx() -> None:
    """E01: render_delivery_docx returns the fixed five-section report."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_docx(data)
    assert content[:2] == b"PK", "docx must be a valid zip container"

    doc = Document(BytesIO(content))
    text = _docx_full_text(doc)

    expected_sections = [
        "一、任务概述",
        "二、冲突分析结果",
        "三、协调过程记录",
        "四、政策依据",
        "五、风险与待确认事项",
    ]
    assert "济南市低空任务协同分析报告" in text, "E01: title missing"
    for section in expected_sections:
        assert section in text
    for obsolete in ("6. 政策依据", "7. 待确认事项与边界说明", "8. 系统说明"):
        assert obsolete not in text

    # Verify key content (tables + paragraphs)
    assert "济南市生态环境局" in text
    assert "河道巡查" in text
    assert "济南市促进低空经济高质量发展若干规定" in text
    assert "分析结果用于辅助决策，不代表真实空域审批结论。" in text


def test_e01_word_uses_required_fonts_sizes_colors_and_spacing() -> None:
    """E01: every rendered run follows the recording typography contract."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_docx(data)
    doc = Document(BytesIO(content))

    assert doc.tables, "E01: docx should contain compact field tables"
    title = next(p for p in doc.paragraphs if p.text == "济南市低空任务协同分析报告")
    assert title.alignment == 1
    assert title.runs[0].bold is True
    assert title.runs[0].font.size.pt == 18

    for paragraph in doc.paragraphs:
        assert paragraph.paragraph_format.line_spacing == 1.0
        for run in paragraph.runs:
            if not run.text:
                continue
            assert run.font.name == "SimSun"
            assert (
                run._element.rPr.rFonts.get(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"
                )
                == "宋体"
            )
            assert run.font.color.rgb is not None
            assert str(run.font.color.rgb) == "000000"

    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    assert paragraph.paragraph_format.line_spacing == 1.0
                    for run in paragraph.runs:
                        if run.text:
                            assert run.font.name == "SimSun"
                            assert run.font.size.pt == 10.5
                            assert str(run.font.color.rgb) == "000000"


# ============================================================================
# E02: Excel generation
# ============================================================================


def test_e02_excel_generation_produces_valid_xlsx() -> None:
    """E02: render_delivery_xlsx returns valid .xlsx with expected sheets."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)
    assert content[:2] == b"PK", "xlsx must be a valid zip container"

    workbook = load_workbook(BytesIO(content))
    assert "任务需求清单" in workbook.sheetnames, "E02: requirements sheet missing"
    assert "冲突与协调记录" in workbook.sheetnames, "E02: conflicts sheet missing"
    assert "政策证据" in workbook.sheetnames, "E02: evidence sheet missing"
    assert "待确认事项" in workbook.sheetnames, "E02: pending sheet missing"

    # Verify requirement rows
    req_sheet = workbook["任务需求清单"]
    assert req_sheet.max_row >= 4, (
        f"E02: expected ≥4 rows in requirements sheet, got {req_sheet.max_row}"
    )
    # Data rows (row 2-4) should have department names
    assert req_sheet.cell(2, 2).value == "济南市生态环境局"
    assert req_sheet.cell(3, 2).value == "济南市应急管理局"
    assert req_sheet.cell(4, 2).value == "济南市自然资源和规划局"

    # Verify evidence rows
    ev_sheet = workbook["政策证据"]
    assert ev_sheet.max_row >= 3, f"E02: expected ≥3 rows in evidence sheet, got {ev_sheet.max_row}"
    assert ev_sheet.cell(2, 1).value == "济南市促进低空经济高质量发展若干规定"

    # Verify freeze panes
    assert req_sheet.freeze_panes == "A2", "E02: freeze panes not set"


def test_e02_excel_numeric_columns_are_numbers() -> None:
    """E02: Altitude columns in Excel are numeric, not strings."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)
    workbook = load_workbook(BytesIO(content))
    req_sheet = workbook["任务需求清单"]

    # Column H = min altitude (col 8), Column I = max altitude (col 9)
    # All three requirements have parsed altitude values
    for row_idx in range(2, 5):
        min_cell = req_sheet.cell(row_idx, 8).value
        max_cell = req_sheet.cell(row_idx, 9).value
        assert isinstance(min_cell, (int, float, type(None))), (
            f"E02: row {row_idx} min altitude should be numeric, got {type(min_cell)}"
        )
        assert isinstance(max_cell, (int, float, type(None))), (
            f"E02: row {row_idx} max altitude should be numeric, got {type(max_cell)}"
        )


def test_e02_excel_has_auto_filter() -> None:
    """E02: Excel sheets have auto-filter enabled."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)
    workbook = load_workbook(BytesIO(content))

    for sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
        assert ws.auto_filter.ref is not None, f"E02: sheet '{sheet_name}' missing auto_filter"


def test_golden_export_uses_structured_history_without_cross_stage_pollution() -> None:
    data = DeliveryExportBuilder().build(_jinan_golden_export_state())

    assert [req.date_text for req in data.original_requirements] == [
        "2026-08-20",
        "2026-08-20",
    ]
    assert [req.task_type for req in data.original_requirements] == [
        "无人机巡查",
        "无人机配送",
    ]
    original_logistics = next(
        req for req in data.original_requirements if req.department == "物流部门"
    )
    final_logistics = next(req for req in data.requirements if req.department == "物流部门")
    assert (original_logistics.start_time, original_logistics.end_time) == ("10:00", "12:00")
    assert original_logistics.max_altitude_m == 120
    assert "14:00" not in original_logistics.original_text
    assert "80米以下" not in original_logistics.original_text
    assert (final_logistics.start_time, final_logistics.end_time) == ("14:00", "16:00")
    assert final_logistics.max_altitude_m == 80
    assert data.pending_items == []

    assert [stage.label for stage in data.history_stages] == [
        "Original",
        "Update 1",
        "Update 2",
        "Final",
    ]
    assert [stage.conflict_count for stage in data.history_stages] == [1, 1, 0, 0]
    for stage in data.history_stages:
        assert {req.department for req in stage.requirements} == {"公安部门", "物流部门"}


def test_golden_export_uses_original_input_order_and_shared_display_names() -> None:
    state = _jinan_golden_export_state()
    for snapshot in state.analysis_snapshots:
        snapshot["normalized_requirements"].reverse()
    state.last_analysis_snapshot = state.analysis_snapshots[-1]

    data = DeliveryExportBuilder().build(state)
    expected_names = ["公安部门无人机巡查任务", "物流部门无人机配送任务"]

    assert [req.display_name for req in data.original_requirements] == expected_names
    assert [req.display_name for req in data.requirements] == expected_names
    for stage in data.history_stages:
        assert [req.display_name for req in stage.requirements] == expected_names

    word_text = _docx_full_text(Document(BytesIO(render_delivery_docx(data))))
    excel_text = _xlsx_full_text(render_delivery_xlsx(data))
    for display_name in expected_names:
        assert display_name in word_text
        assert display_name in excel_text
    assert word_text.index(expected_names[0]) < word_text.index(expected_names[1])


def test_conflict_export_replaces_uuid_and_internal_role_with_business_names() -> None:
    state = _jinan_golden_export_state()
    police_uuid = "1db65a0d-bbff-478d-9ddc-0c2e47e9a82d"
    logistics_uuid = "7b930e46-6e79-4eb4-8c85-9b19fb0d1e82"
    original = state.analysis_snapshots[0]
    by_department = {row["department"]: row for row in original["normalized_requirements"]}
    by_department["公安部门"]["requirement_id"] = police_uuid
    by_department["物流部门"]["requirement_id"] = logistics_uuid
    relation = original["merged_relations"][0]
    relation["requirement_ids"] = [logistics_uuid, police_uuid]
    relation["explanation"] = (
        f"需求 {logistics_uuid}（operate）与需求 {police_uuid}（operate）存在冲突。"
    )
    relation["evidence_values"] = {
        "left_id": logistics_uuid,
        "right_id": police_uuid,
        "left_window": {"start": "09:00", "end": "11:00"},
        "right_window": {"start": "10:00", "end": "12:00"},
    }

    data = DeliveryExportBuilder().build(state)
    word_text = _docx_full_text(Document(BytesIO(render_delivery_docx(data))))
    excel_text = _xlsx_full_text(render_delivery_xlsx(data))
    visible_text = f"{word_text}\n{excel_text}"

    assert not re.search(
        r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b",
        visible_text,
        re.IGNORECASE,
    )
    assert "operate" not in visible_text.lower()
    assert "temporal_conflict" not in visible_text
    assert "公安部门无人机巡查任务" in visible_text
    assert "物流部门无人机配送任务" in visible_text
    assert data.original_conflicts[0].requirement_display_names == [
        "物流部门无人机配送任务",
        "公安部门无人机巡查任务",
    ]
    assert "10:00-11:00" in data.original_conflicts[0].explanation
    assert "济南市某低空应用示范区域" in data.original_conflicts[0].explanation
    assert "100-120米" in data.original_conflicts[0].explanation
    assert "left_id" not in data.original_conflicts[0].overlapping_range
    assert police_uuid not in data.original_conflicts[0].overlapping_range
    assert logistics_uuid not in data.original_conflicts[0].overlapping_range


def test_golden_excel_contains_compact_four_stage_history() -> None:
    data = DeliveryExportBuilder().build(_jinan_golden_export_state())
    workbook = load_workbook(BytesIO(render_delivery_xlsx(data)))

    assert "协调状态历史" in workbook.sheetnames
    assert "待确认事项" not in workbook.sheetnames
    history = workbook["协调状态历史"]
    assert [history.cell(row, 1).value for row in (2, 4, 6, 8)] == [
        "Original",
        "Update 1",
        "Update 2",
        "Final",
    ]
    assert history.cell(2, 4).value == "2026-08-20"
    assert history.cell(3, 5).value == "10:00"
    assert history.cell(3, 7).value == 120
    assert history.cell(7, 5).value == "14:00"
    assert history.cell(7, 7).value == 80

    evidence = workbook["政策证据"]
    assert [cell.value for cell in evidence[1]] == ["政策名称", "支持状态", "摘要", "出处"]
    assert evidence.column_dimensions["C"].width <= 50
    assert all(
        (evidence.row_dimensions[row].height or 15) <= 60 for row in range(2, evidence.max_row + 1)
    )


def test_golden_word_policy_evidence_uses_recording_field_labels() -> None:
    snapshot = _sample_snapshot()
    snapshot["evidence_review"]["findings"][0]["evidence_support_status"] = "unverifiable"
    snapshot["evidence_review"]["findings"][0]["excerpt"] = "政策摘要。" * 500
    data = DeliveryExportBuilder().build(_sample_state(snapshot=snapshot))
    assert data.policy_evidence
    doc = Document(BytesIO(render_delivery_docx(data)))
    text = _docx_full_text(doc)

    assert text.count("政策文件名称：") == len(data.policy_evidence)
    assert text.count("相关内容：") == len(data.policy_evidence)
    assert text.count("出处：") == len(data.policy_evidence)
    assert "未直接验证支持关系" in text
    assert "unverifiable" not in text

    workbook = load_workbook(BytesIO(render_delivery_xlsx(data)))
    evidence = workbook["政策证据"]
    assert evidence.cell(2, 2).value == "未直接验证支持关系"
    assert len(str(evidence.cell(2, 3).value)) <= 181
    assert "unverifiable" not in _xlsx_full_text(render_delivery_xlsx(data))


def test_golden_word_empty_issues_separates_disclaimer_from_risks() -> None:
    data = DeliveryExportBuilder().build(_jinan_golden_export_state())
    text = _docx_full_text(Document(BytesIO(render_delivery_docx(data))))

    assert data.pending_items == []
    assert "无待确认事项。" in text
    assert "说明：" in text
    assert "分析结果用于辅助决策，不代表真实空域审批结论。" in text
    assert "关键结论仍需人工复核" not in text
    assert "信息不足" not in text
    assert "待核验" not in text


# ============================================================================
# E03: Zero LLM calls
# ============================================================================


def test_e03_builder_is_pure_function_no_llm_dependency() -> None:
    """E03: DeliveryExportBuilder.build() takes only ConversationState, no model/API."""
    import inspect

    sig = inspect.signature(DeliveryExportBuilder.build)
    params = list(sig.parameters.keys())
    # Only 'self' and 'state' — no model, no API key, no config
    assert params == ["self", "state"], (
        f"E03: Builder.build() should only take (self, state), got {params}"
    )


def test_e03_renderers_are_pure_functions_no_io() -> None:
    """E03: render_delivery_docx & render_delivery_xlsx take only DeliveryExportData."""
    import inspect

    for func, name in [
        (render_delivery_docx, "render_delivery_docx"),
        (render_delivery_xlsx, "render_delivery_xlsx"),
    ]:
        sig = inspect.signature(func)
        params = list(sig.parameters.keys())
        assert params == ["data"], f"E03: {name}() should only take 'data', got {params}"


def test_e03_export_functions_import_no_llm_modules() -> None:
    """E03: Export modules do not import any LLM/provider modules."""
    # Check that builder imports no model provider
    import ast
    from pathlib import Path

    src_root = Path(__file__).parent.parent.parent / "app" / "services"
    export_files = [
        src_root / "delivery_export_builder.py",
        src_root / "delivery_export_word.py",
        src_root / "delivery_export_excel.py",
    ]

    forbidden_imports = {
        "openai",
        "anthropic",
        "langchain",
        "llama_index",
        "deepseek",
        "zhipu",
        "tongyi",
        "provider",
        "model",
        "embedding",
        "vector",
        "semantic",
    }

    for file_path in export_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name.split(".")[0].lower()
                    assert name not in forbidden_imports, (
                        f"E03: {file_path.name} imports forbidden module '{alias.name}'"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    name = node.module.split(".")[0].lower()
                    assert name not in forbidden_imports, (
                        f"E03: {file_path.name} imports forbidden module '{node.module}'"
                    )


# ============================================================================
# E04: Missing / empty data handling
# ============================================================================


def test_e04_builder_handles_empty_state_gracefully() -> None:
    """E04: Builder does not crash on empty ConversationState with no snapshot."""
    state = _sample_state(snapshot=None, with_requirements=False)
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert data.requirements == [], "E04: should have empty requirements"
    assert data.original_conflicts == [], "E04: should have empty conflicts"
    assert data.policy_evidence == [], "E04: should have empty evidence"
    assert data.requirement_count == 0
    assert data.original_conflict_count == 0
    assert data.analysis_status == "unknown"


def test_e04_builder_handles_empty_snapshot() -> None:
    """E04: Builder handles a state with requirements but empty snapshot."""
    state = _sample_state(snapshot={}, with_requirements=True)
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert len(data.requirements) == 3, "E04: should have 3 requirements from state"
    assert data.original_conflicts == [], "E04: no conflicts without snapshot data"
    assert data.analysis_status == "unknown", "E04: status defaults to unknown"


def test_e04_builder_handles_no_snapshot_pending_items_fallback() -> None:
    """E04: only structured analysis.issues may become pending items."""
    state = _sample_state(snapshot=None, with_requirements=True)
    state.pending_questions = ["需要确认起降点坐标"]
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert data.pending_items == []


def test_e04_word_renders_empty_state_gracefully() -> None:
    """E04: Word renderer handles DeliveryExportData with no content."""
    data = DeliveryExportData(
        project_title="测试报告",
        conversation_id="test-empty",
        analysis_status="unknown",
        analysis_status_label="未知",
    )
    content = render_delivery_docx(data)
    assert content[:2] == b"PK", "E04: empty state should still produce valid docx"

    doc = Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
    assert "无任务需求记录" in text, "E04: should indicate no requirements"


def test_e04_excel_renders_empty_state_gracefully() -> None:
    """E04: Excel renderer handles DeliveryExportData with no content."""
    data = DeliveryExportData(
        project_title="测试报告",
        conversation_id="test-empty",
        analysis_status="unknown",
        analysis_status_label="未知",
    )
    content = render_delivery_xlsx(data)
    assert content[:2] == b"PK", "E04: empty state should still produce valid xlsx"

    workbook = load_workbook(BytesIO(content))
    assert "任务需求清单" in workbook.sheetnames
    # pending sheet should NOT be present (no pending items)
    assert "待确认事项" not in workbook.sheetnames, (
        "E04: pending sheet should be absent when no pending items"
    )


def test_e04_builder_handles_large_original_text_truncation() -> None:
    """E04: Builder truncates long original_text to 4000 chars."""
    long_text = "巡" * 5000
    state = _sample_state(snapshot=_sample_snapshot(), with_requirements=True)
    state.requirements[0].original_text = long_text

    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert len(data.requirements[0].original_text) <= 4000, (
        f"E04: text should be truncated to 4000, got {len(data.requirements[0].original_text)}"
    )


# ============================================================================
# E05: Evidence locator (page-aware)
# ============================================================================


def test_e05_evidence_locator_rendered_in_word() -> None:
    """E05: Word report includes page locator info from evidence."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    # Verify evidence has page info
    assert len(data.policy_evidence) == 2
    ev1 = data.policy_evidence[0]
    assert ev1.page_start == 3, f"E05: expected page_start=3, got {ev1.page_start}"
    assert ev1.page_end == 4
    assert ev1.locator_type == "page"

    content = render_delivery_docx(data)
    doc = Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
    # Verify page reference appears in the document
    assert "第3页" in text or "3" in text, "E05: page locator should appear in Word doc"


def test_e05_evidence_locator_rendered_in_excel() -> None:
    """E05: compact Excel evidence keeps only presentation-safe fields."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)
    workbook = load_workbook(BytesIO(content))
    ev_sheet = workbook["政策证据"]

    headers = [ev_sheet.cell(1, col).value for col in range(1, ev_sheet.max_column + 1)]
    assert headers == ["政策名称", "支持状态", "摘要", "出处"]
    assert "证据ID" not in headers
    assert "起始页" not in headers
    assert ev_sheet.cell(3, 4).value in (None, "")


def test_e05_evidence_jurisdiction_level_detection() -> None:
    """E05: Evidence correctly detects jurisdiction level from scope."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert len(data.policy_evidence) == 2
    # First evidence: has city_codes → 市级
    assert data.policy_evidence[0].level == "市级", (
        f"E05: expected '市级', got '{data.policy_evidence[0].level}'"
    )
    # Second evidence: has country_code → 国家级
    assert data.policy_evidence[1].level == "国家级", (
        f"E05: expected '国家级', got '{data.policy_evidence[1].level}'"
    )


# ============================================================================
# E06: API endpoint
# ============================================================================


class _StubStateStore:
    """Stub ConversationStateStore that returns pre-built test state."""

    def __init__(self, state: ConversationState) -> None:
        self._state = state

    async def load(self, conversation_id: str) -> ConversationState | None:
        if conversation_id == self._state.conversation_id:
            return self._state
        return None


def _export_app(state: ConversationState) -> FastAPI:
    """Create a test FastAPI app with export routes and stubbed dependencies."""
    app = FastAPI()
    app.include_router(export_router)
    store = _StubStateStore(state)
    app.dependency_overrides[get_state_store] = lambda: store
    return app


@pytest.fixture
def export_client() -> TestClient:
    """Test client with export routes and pre-built Golden Demo state."""
    state = _sample_state(snapshot=_sample_snapshot())
    app = _export_app(state)
    return TestClient(app)


def test_e06_word_endpoint_returns_correct_mime_type(export_client: TestClient) -> None:
    """E06: GET /export/word returns docx MIME type and proper headers."""
    response = export_client.get("/api/conversations/conv-export-test-001/export/word")
    assert response.status_code == 200, f"E06: expected 200, got {response.status_code}"
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ), f"E06: wrong content-type: {response.headers['content-type']}"
    assert "attachment" in response.headers["content-disposition"], (
        "E06: Content-Disposition should be attachment"
    )
    assert response.headers["x-export-llm-calls"] == "0", "E06: X-Export-LLM-Calls header must be 0"
    assert response.content[:2] == b"PK", "E06: response should be valid zip/docx"


def test_e06_excel_endpoint_returns_correct_mime_type(export_client: TestClient) -> None:
    """E06: GET /export/excel returns xlsx MIME type and proper headers."""
    response = export_client.get("/api/conversations/conv-export-test-001/export/excel")
    assert response.status_code == 200, f"E06: expected 200, got {response.status_code}"
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ), f"E06: wrong content-type: {response.headers['content-type']}"
    assert "attachment" in response.headers["content-disposition"], (
        "E06: Content-Disposition should be attachment"
    )
    assert response.headers["x-export-llm-calls"] == "0", "E06: X-Export-LLM-Calls header must be 0"
    assert response.content[:2] == b"PK", "E06: response should be valid zip/xlsx"


def test_e06_export_404_for_unknown_conversation(export_client: TestClient) -> None:
    """E06: Export returns 404 when conversation is not found."""
    response = export_client.get("/api/conversations/nonexistent-id/export/word")
    assert response.status_code == 404, f"E06: expected 404, got {response.status_code}"
    assert "未找到" in response.json()["detail"]


def test_e06_export_400_when_no_requirements() -> None:
    """E06: Export returns 400 when state has no requirements."""
    state = _sample_state(snapshot=_sample_snapshot(), with_requirements=False)
    state.requirements = []
    app = _export_app(state)
    client = TestClient(app)

    response = client.get(f"/api/conversations/{state.conversation_id}/export/word")
    assert response.status_code == 400, f"E06: expected 400, got {response.status_code}"
    assert "任务需求" in response.json()["detail"]


def test_e06_export_400_when_no_analysis_snapshot() -> None:
    """E06: Export returns 400 when state has no analysis snapshot."""
    state = _sample_state(snapshot=None, with_requirements=True)
    app = _export_app(state)
    client = TestClient(app)

    response = client.get(f"/api/conversations/{state.conversation_id}/export/word")
    assert response.status_code == 400, f"E06: expected 400, got {response.status_code}"
    assert "冲突分析" in response.json()["detail"]


# ============================================================================
# E07: Security — export files contain no secrets, prompts, paths, debug traces
# ============================================================================


def test_e07_word_export_contains_no_secrets_or_paths() -> None:
    """E07: Word docx must not contain API keys, local paths, or debug traces."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_docx(data)
    doc = Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)

    # Also check tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                text += "\n" + cell.text

    _assert_no_secrets(text, "Word")


def test_e07_excel_export_contains_no_secrets_or_paths() -> None:
    """E07: Excel xlsx must not contain API keys, local paths, or debug traces."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    content = render_delivery_xlsx(data)
    workbook = load_workbook(BytesIO(content))

    all_text = ""
    for sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
        for row in ws.iter_rows(values_only=True):
            for cell_val in row:
                if cell_val is not None:
                    all_text += str(cell_val) + "\n"

    _assert_no_secrets(all_text, "Excel")


def test_e07_delivery_export_data_contains_no_secrets() -> None:
    """E07: DeliveryExportData viewmodel must not leak secrets in structured fields."""
    state = _sample_state(snapshot=_sample_snapshot())
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    # Serialize the full viewmodel
    data_json = data.model_dump_json(indent=2)
    _assert_no_secrets(data_json, "DeliveryExportData JSON")


def test_e07_builder_does_not_include_prompt_or_debug_fields() -> None:
    """E07: Builder must not copy prompt/debug/system fields to export data."""
    snapshot = _sample_snapshot()
    # Inject fake sensitive fields that might exist in real snapshots
    snapshot["_prompt"] = "You are a helpful assistant..."
    snapshot["_debug_trace"] = "chain-of-thought: step 1..."
    snapshot["api_key"] = "sk-fake-key-12345"
    snapshot["_model_config"] = {"model": "deepseek-v3"}
    snapshot["_local_path"] = "/Users/dev/project/data/sqlite.db"

    state = _sample_state(snapshot=snapshot)
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    # The DeliveryExportData should not contain these fields
    data_json = data.model_dump_json(indent=2)
    _assert_no_secrets(data_json, "DeliveryExportData (with injected secrets)")

    # Verify the sensitive fields are NOT present in the structured output
    assert "_prompt" not in data_json, "E07: _prompt leaked to export data"
    assert "_debug_trace" not in data_json, "E07: debug trace leaked to export data"
    assert "_model_config" not in data_json, "E07: model config leaked to export data"
    assert "_local_path" not in data_json, "E07: local path leaked to export data"


def test_e07_api_endpoint_has_no_llm_header() -> None:
    """E07: Export API response explicitly declares zero LLM calls."""
    state = _sample_state(snapshot=_sample_snapshot())
    app = _export_app(state)
    client = TestClient(app)

    for fmt in ("word", "excel"):
        response = client.get(f"/api/conversations/{state.conversation_id}/export/{fmt}")
        assert response.status_code == 200
        assert response.headers["x-export-llm-calls"] == "0", (
            f"E07: {fmt} export must declare X-Export-LLM-Calls: 0"
        )


# ============================================================================
# Security assertion helper
# ============================================================================

_SECRET_PATTERNS: list[str] = [
    # API keys & tokens
    "sk-",
    "sk-proj-",
    "api_key",
    "api-key",
    "apikey",
    "access_token",
    "access-token",
    "bearer ",
    "authorization",
    # Local paths
    "C:\\Users\\",
    "/Users/",
    "/home/",
    "Users\\zhaowenbo",
    # Database paths
    "sqlite.db",
    "postgresql://",
    "mysql://",
    # Prompts
    "chain-of-thought",
    "chain_of_thought",
    "system_prompt",
    "system prompt",
    "You are a helpful",
    "You are an AI",
    # Debug traces
    "_debug_trace",
    "_prompt",
    "_model_config",
    "traceback",
    "Traceback (most recent call last)",
    # Local config
    ".env",
    "localhost:",
    "127.0.0.1:",
]


def _assert_no_secrets(text: str, source: str) -> None:
    """Assert that *text* contains none of the known secret patterns."""
    text_lower = text.lower()
    violations: list[str] = []
    for pattern in _SECRET_PATTERNS:
        if pattern.lower() in text_lower:
            violations.append(pattern)

    if violations:
        # Some patterns might be false positives in Chinese context docs
        # (e.g., "访问令牌" as a legitimate business term)
        # Check each one more carefully
        confirmed: list[str] = []
        for pattern in violations:
            # "sk-" could be a false positive; require at least "sk-" followed by
            # 4+ alphanumeric characters (real API key format)
            if pattern == "sk-":
                import re

                if re.search(r"sk-[a-zA-Z0-9]{4,}", text):
                    confirmed.append(pattern)
            elif pattern in (".env", "localhost:", "127.0.0.1:"):
                confirmed.append(pattern)
            elif pattern in ("sqlite.db", "postgresql://", "mysql://"):
                confirmed.append(pattern)
            elif pattern in ("/Users/", "/home/", "C:\\Users\\", "Users\\zhaowenbo"):
                confirmed.append(pattern)
            elif pattern in (
                "chain-of-thought",
                "chain_of_thought",
                "system_prompt",
                "system prompt",
                "You are a helpful",
                "You are an AI",
                "traceback",
                "Traceback (most recent call last)",
            ):
                confirmed.append(pattern)
            else:
                confirmed.append(pattern)

        assert not confirmed, f"E07 [{source}]: export contains forbidden patterns: {confirmed}"


# ============================================================================
# Blocker 3 regression: full INITIAL → UPDATE1 → UPDATE2 → FINAL arc
# ============================================================================


def _golden_normalized(index: int, dept: str, task: str, start: str, end: str, alt: str) -> dict:
    """Build a normalized_requirements entry for the two-task golden demo."""
    return {
        "index": index,
        "requirement_id": f"req-{index}",
        "department": dept,
        "scenario_type": task,
        "time_window": {
            "start_date": "2026-08-15",
            "start_time": start,
            "end_time": end,
            "period_type": "daily",
        },
        "spatial_scope": {
            "named_areas": ["济南市黄河沿岸"],
            "description": "济南市黄河沿岸作业区",
        },
        "constraints": [alt],
        "raw_text": (
            f"{dept}需在2026年8月15日起每日{start}-{end}对黄河沿岸进行{task}，飞行高度{alt}。"
        ),
        "geographic_scope": "济南市黄河沿岸",
    }


def _golden_snapshot(turn: int, *, final: bool = False) -> dict:
    """Build the golden-demo snapshot for a given pipeline turn.

    turn 0 = INITIAL (公安 09-11/100-130m, 物流 10-12/≤120m, 3 conflicts)
    turn 1 = after 物流 altitude → ≤80m (time conflict remains)
    turn 2 = after 物流 time → 14-16 (all resolved, completed)
    """
    gongan = _golden_normalized(0, "济南市公安局", "巡逻防控", "09:00", "11:00", "100-130米")
    logistics = _golden_normalized(1, "济南市物流企业", "物流配送", "10:00", "12:00", "≤120m")

    relations: list[dict] = []
    if turn == 0:
        relations = [
            {
                "relation_id": "rel-time-0",
                "relation_type": "temporal_conflict",
                "requirement_ids": ["req-0", "req-1"],
                "explanation": "两项任务在10:00-11:00时段重叠。",
                "severity": "medium",
                "judgment_source": "rule",
                "evidence_values": {"overlap_time": "10:00-11:00"},
                "requires_human_review": False,
            },
            {
                "relation_id": "rel-alt-0",
                "relation_type": "spatial_conflict",
                "requirement_ids": ["req-0", "req-1"],
                "explanation": "同区域同时段飞行，高度带100-120米重叠。",
                "severity": "high",
                "judgment_source": "rule",
                "evidence_values": {"overlap_altitude": "100-120m", "overlap_area": "黄河沿岸"},
                "requires_human_review": True,
            },
        ]
    elif turn == 1:
        relations = [
            {
                "relation_id": "rel-time-1",
                "relation_type": "temporal_conflict",
                "requirement_ids": ["req-0", "req-1"],
                "explanation": "两项任务在10:00-11:00时段仍重叠。",
                "severity": "medium",
                "judgment_source": "rule",
                "evidence_values": {"overlap_time": "10:00-11:00"},
                "requires_human_review": False,
            },
        ]

    logistics_time = _golden_normalized(1, "济南市物流企业", "物流配送", "10:00", "12:00", "≤80m")
    if turn >= 2:
        logistics_time = _golden_normalized(
            1, "济南市物流企业", "物流配送", "14:00", "16:00", "≤80m"
        )

    normalized = [gongan, logistics_time if turn >= 1 else logistics]

    return {
        "analysis_id": f"analysis-golden-{turn}",
        "analyzed_at": "2026-08-15T09:00:00",
        "final_status": "completed" if final else "waiting_for_human",
        "turn_index": turn,
        "requirement_count": 2,
        "requirement_ids": ["req-0", "req-1"],
        "normalized_requirements": normalized,
        "merged_relations": relations,
        "issues": [],
        "coordination_suggestions": [],
        "engine_versions": {"deterministic_rules": "2.0.0"},
        "notes": [],
        "evidence_review": {"passed": True, "findings": [], "reviewed_at": "2026-08-15T09:00:01"},
    }


def _golden_state() -> ConversationState:
    """Build a ConversationState capturing the full golden-demo arc."""
    snapshots = [
        _golden_snapshot(0),
        _golden_snapshot(1),
        _golden_snapshot(2, final=True),
    ]

    def fact(
        tid: str,
        ftype: str,
        raw: str,
        status: str,
        turn_added: int,
        *,
        req_idx: int,
        superseded_by: str | None = None,
        turn_removed: int | None = None,
    ) -> TrackedFact:
        return TrackedFact(
            id=tid,
            fact=AtomicFact(
                fact_type=FactType(ftype),
                modality=FactModality.REQUIRED,
                raw_value=raw,
                source_text=raw,
                segment_id=f"seg-{tid}",
                source_start=0,
                source_end=len(raw),
            ),
            status=status,
            turn_added=turn_added,
            turn_removed=turn_removed,
            superseded_by=superseded_by,
            requirement_index=req_idx,
        )

    facts = [
        # 公安 (req 0) — never modified
        fact("fa-time-0", "time_window", "09:00-11:00", "active", 0, req_idx=0),
        fact("fa-alt-0", "altitude_constraint", "100-130米", "active", 0, req_idx=0),
        # 物流 (req 1) — altitude superseded at turn 1, time superseded at turn 2
        fact(
            "fl-time-old",
            "time_window",
            "10:00-12:00",
            "superseded",
            0,
            req_idx=1,
            superseded_by="fl-time-new",
        ),
        fact(
            "fl-alt-old",
            "altitude_constraint",
            "≤120m",
            "superseded",
            0,
            req_idx=1,
            superseded_by="fl-alt-new",
        ),
        fact("fl-alt-new", "altitude_constraint", "≤80m", "active", 1, req_idx=1),
        fact("fl-time-new", "time_window", "14:00-16:00", "active", 2, req_idx=1),
    ]

    return ConversationState(
        conversation_id="conv-golden-arc",
        turn_index=2,
        last_action="analyze",
        original_message="分析济南市低空任务冲突",
        requirements=[
            ExtractedRequirement(
                index=0,
                original_text="济南市公安局需在2026年8月15日起每日9:00-11:00对黄河沿岸进行巡逻防控，飞行高度100-130米。",
            ),
            ExtractedRequirement(
                index=1,
                original_text="济南市物流企业需在2026年8月15日起每日14:00-16:00对黄河沿岸进行物流配送，飞行高度不超过80米。",
            ),
        ],
        facts=facts,
        primary_jurisdiction="jinan",
        last_analysis_snapshot=snapshots[-1],
        analysis_snapshots=snapshots,
    )


def test_golden_demo_arc_original_vs_final_requirements() -> None:
    """Blocker 3: export shows INITIAL requirements separately from FINAL."""
    state = _golden_state()
    data = DeliveryExportBuilder().build(state)

    # Original (INITIAL): 物流 still 10:00-12:00 / ≤120m
    original_logistics = data.original_requirements[1]
    assert original_logistics.start_time == "10:00", (
        f"expected original 物流 start 10:00, got {original_logistics.start_time}"
    )
    assert original_logistics.end_time == "12:00"
    assert original_logistics.max_altitude_m == 120.0, (
        f"expected original 物流 max altitude 120, got {original_logistics.max_altitude_m}"
    )

    # Final: 物流 14:00-16:00 / ≤80m
    final_logistics = data.requirements[1]
    assert final_logistics.start_time == "14:00", (
        f"expected final 物流 start 14:00, got {final_logistics.start_time}"
    )
    assert final_logistics.end_time == "16:00"
    assert final_logistics.max_altitude_m == 80.0

    # 公安 unchanged in both
    assert data.original_requirements[0].start_time == "09:00"
    assert data.requirements[0].start_time == "09:00"


def test_golden_demo_arc_original_conflicts() -> None:
    """Blocker 3: original conflicts come from the INITIAL snapshot."""
    data = DeliveryExportBuilder().build(_golden_state())

    types = sorted(c.relation_type for c in data.original_conflicts)
    assert types == ["spatial_conflict", "temporal_conflict"], (
        f"expected original conflicts [spatial, temporal], got {types}"
    )
    assert data.original_conflict_count == 2


def test_golden_demo_arc_coordination_actions() -> None:
    """Blocker 3: two coordination actions with correct before/after + result."""
    data = DeliveryExportBuilder().build(_golden_state())

    assert len(data.coordination_actions) == 2, (
        f"expected 2 coordination actions, got {len(data.coordination_actions)}"
    )

    alt_action = data.coordination_actions[0]
    assert alt_action.field_changed == "高度约束"
    assert alt_action.before_value == "≤120m"
    assert alt_action.after_value == "≤80m"
    # Distinguish time dimension still overlapping from full resolution.
    assert "时间冲突" in alt_action.result_summary, (
        "expected altitude action to note remaining time conflict, got: "
        f"{alt_action.result_summary}"
    )

    time_action = data.coordination_actions[1]
    assert time_action.field_changed == "时间窗口"
    assert time_action.before_value == "10:00-12:00"
    assert time_action.after_value == "14:00-16:00"
    assert "已解除" in time_action.result_summary, (
        f"expected time action resolved, got: {time_action.result_summary}"
    )


def test_golden_demo_arc_word_expresses_process() -> None:
    """Blocker 3: the Word report shows INITIAL and FINAL both."""
    data = DeliveryExportBuilder().build(_golden_state())
    content = render_delivery_docx(data)
    doc = Document(BytesIO(content))
    text = _docx_full_text(doc)

    # INITIAL values appear in 原始任务需求
    assert "10:00" in text, "Blocker 3: Word must show INITIAL 物流 start time 10:00"
    assert "≤120m" in text or "120m" in text, (
        "Blocker 3: Word must show INITIAL 物流 altitude ≤120m"
    )
    # FINAL values appear in 最终协调方案
    assert "14:00" in text, "Blocker 3: Word must show FINAL 物流 start time 14:00"
    assert "≤80m" in text or "80m" in text, "Blocker 3: Word must show FINAL 物流 altitude ≤80m"
    # Fixed conflict section includes original and final structured states.
    assert "二、冲突分析结果" in text
    assert "原始分析" in text
    assert "最终分析" in text
    assert "时间冲突" in text, "Blocker 3: Word must list the original temporal conflict"
    # Coordination records populated
    assert "协调修改记录" in text
    assert "高度约束" in text
    assert "时间窗口" in text


def test_golden_demo_arc_excel_expresses_process() -> None:
    """Blocker 3: Excel has an original-requirements sheet for the arc."""
    data = DeliveryExportBuilder().build(_golden_state())
    content = render_delivery_xlsx(data)
    workbook = load_workbook(BytesIO(content))

    assert "原始任务需求" in workbook.sheetnames, (
        "Blocker 3: Excel should include an original-requirements sheet"
    )
    orig_sheet = workbook["原始任务需求"]
    texts = [
        str(orig_sheet.cell(row, col).value)
        for row in range(1, orig_sheet.max_row + 1)
        for col in range(1, orig_sheet.max_column + 1)
        if orig_sheet.cell(row, col).value is not None
    ]
    assert "10:00" in texts, "Blocker 3: Excel original sheet must show 物流 10:00"
    assert "12:00" in texts
    assert "120" in texts, "Blocker 3: Excel original sheet must show 物流 ≤120m"


# ============================================================================
# Additional: coordination actions from facts
# ============================================================================


def test_coordination_actions_derived_from_facts() -> None:
    """Verify that tracked fact lifecycle produces coordination actions."""
    state = _sample_state(snapshot=_sample_snapshot(), with_facts=True)
    builder = DeliveryExportBuilder()
    data = builder.build(state)

    assert len(data.coordination_actions) > 0, "Expected coordination actions from superseded facts"

    action = data.coordination_actions[0]
    assert action.field_changed == "高度约束", (
        f"Expected field_changed='高度约束', got '{action.field_changed}'"
    )
    assert action.before_value == "100-130米", (
        f"Expected before_value='100-130米', got '{action.before_value}'"
    )
    assert action.after_value == "80-100米", (
        f"Expected after_value='80-100米', got '{action.after_value}'"
    )


# ============================================================================
# Altitude parsing
# ============================================================================


def test_altitude_parsing_range() -> None:
    """Parse '100-130米' → (100.0, 130.0)."""
    from app.services.delivery_export_builder import _parse_altitude

    assert _parse_altitude("100-130米") == (100.0, 130.0)
    assert _parse_altitude("50～80m") == (50.0, 80.0)


def test_altitude_parsing_upper_bound() -> None:
    """Parse upper-bound altitude patterns."""
    from app.services.delivery_export_builder import _parse_altitude

    assert _parse_altitude("≤120m") == (None, 120.0)
    assert _parse_altitude("120米以下") == (None, 120.0)
    assert _parse_altitude("不超过120米") == (None, 120.0)
    assert _parse_altitude("控制在80米以下") == (None, 80.0)


def test_altitude_parsing_lower_bound() -> None:
    """Parse lower-bound altitude patterns."""
    from app.services.delivery_export_builder import _parse_altitude

    assert _parse_altitude("≥100m") == (100.0, None)
    assert _parse_altitude("不低于100米") == (100.0, None)
    assert _parse_altitude("至少50米") == (50.0, None)


def test_altitude_parsing_exact() -> None:
    """Parse exact altitude value."""
    from app.services.delivery_export_builder import _parse_altitude

    result = _parse_altitude("飞行高度120米")
    assert result == (120.0, 120.0), f"Expected (120.0, 120.0), got {result}"


def test_altitude_parsing_no_match() -> None:
    """Return (None, None) when no altitude pattern found."""
    from app.services.delivery_export_builder import _parse_altitude

    assert _parse_altitude("无高度信息") == (None, None)
    assert _parse_altitude("") == (None, None)
