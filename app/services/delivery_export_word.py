"""Deterministic five-section Word renderer for recording delivery."""

from __future__ import annotations

from io import BytesIO
from typing import Any, cast

from docx import Document
from docx.document import Document as DocumentClass
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from app.schemas.delivery_export import DeliveryExportData, ExportRequirement

_FONT_LATIN = "SimSun"
_FONT_EAST_ASIA = "宋体"
_BLACK = RGBColor(0, 0, 0)
_BODY_SIZE = Pt(12)
_TABLE_SIZE = Pt(10.5)
_TITLE_SIZE = Pt(18)
_H1_SIZE = Pt(14)
_H2_SIZE = Pt(12)
_DISCLAIMER = "分析结果用于辅助决策，不代表真实空域审批结论。"


def _set_run(run: Run, *, size: Any, bold: bool = False) -> None:
    run.font.name = _FONT_LATIN
    run.font.size = size
    run.font.bold = bold
    run.font.color.rgb = _BLACK
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    for attribute, value in (
        ("w:ascii", _FONT_LATIN),
        ("w:hAnsi", _FONT_LATIN),
        ("w:eastAsia", _FONT_EAST_ASIA),
        ("w:cs", _FONT_LATIN),
    ):
        rfonts.set(qn(attribute), value)


def _paragraph(
    doc: DocumentClass,
    text: str,
    *,
    size: Any = _BODY_SIZE,
    bold: bool = False,
    align: WD_PARAGRAPH_ALIGNMENT | None = None,
) -> Paragraph:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.line_spacing = 1.0
    if align is not None:
        paragraph.alignment = align
    _set_run(paragraph.add_run(text), size=size, bold=bold)
    return paragraph


def _section(doc: DocumentClass, text: str) -> None:
    paragraph = _paragraph(doc, text, size=_H1_SIZE, bold=True)
    paragraph.paragraph_format.space_before = Pt(10)
    paragraph.paragraph_format.space_after = Pt(4)


def _subsection(doc: DocumentClass, text: str) -> None:
    paragraph = _paragraph(doc, text, size=_H2_SIZE, bold=True)
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(2)


def _field_table(doc: DocumentClass, rows: list[tuple[str, str]]) -> Table:
    table = cast(Table, doc.add_table(rows=0, cols=2))
    table.style = "Table Grid"
    table.autofit = False
    for label, value in rows:
        cells = table.add_row().cells  # type: ignore[no-untyped-call]
        cells[0].width = Inches(1.35)
        cells[1].width = Inches(4.85)
        cells[0].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cells[1].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cells[0].text = label
        cells[1].text = value or "-"
        for run in cells[0].paragraphs[0].runs:
            run.bold = True
    return table


def _altitude_text(req: ExportRequirement) -> str:
    if req.altitude_description:
        return req.altitude_description
    if req.min_altitude_m is not None and req.max_altitude_m is not None:
        return f"{req.min_altitude_m:g}-{req.max_altitude_m:g}米"
    if req.max_altitude_m is not None:
        return f"{req.max_altitude_m:g}米以下"
    if req.min_altitude_m is not None:
        return f"{req.min_altitude_m:g}米以上"
    return "-"


def _time_text(req: ExportRequirement) -> str:
    time_range = f"{req.start_time}-{req.end_time}" if req.start_time or req.end_time else ""
    return " ".join(value for value in (req.date_text, time_range) if value) or "-"


def _requirement_table(doc: DocumentClass, req: ExportRequirement) -> None:
    _field_table(
        doc,
        [
            ("部门", req.department),
            ("任务类型", req.task_type),
            ("日期与时间", _time_text(req)),
            ("作业区域", req.area),
            ("飞行高度", _altitude_text(req)),
        ],
    )


def _locator_text(page_start: int | None, page_end: int | None, locator_type: str) -> str:
    if page_start is not None:
        if page_end is not None and page_end != page_start:
            return f"第{page_start}-{page_end}页"
        return f"第{page_start}页"
    return locator_type if locator_type and locator_type != "unavailable" else "-"


def _relation_label(value: str) -> str:
    return {
        "temporal_conflict": "时间冲突",
        "spatial_conflict": "空间冲突",
        "resource_conflict": "资源冲突",
        "responsibility_conflict": "职责冲突",
        "policy_conflict": "政策冲突",
        "objective_conflict": "目标冲突",
    }.get(value, value)


def _format_all_text(doc: DocumentClass) -> None:
    """Apply the font contract to direct paragraphs and every table cell."""
    for paragraph in doc.paragraphs:
        paragraph.paragraph_format.line_spacing = 1.0
        for run in paragraph.runs:
            size = run.font.size or _BODY_SIZE
            bold = bool(run.bold)
            _set_run(run, size=size, bold=bold)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.line_spacing = 1.0
                    paragraph.paragraph_format.space_before = Pt(0)
                    paragraph.paragraph_format.space_after = Pt(0)
                    for run in paragraph.runs:
                        _set_run(run, size=_TABLE_SIZE, bold=bool(run.bold))


def render_delivery_docx(data: DeliveryExportData) -> bytes:
    """Render only persisted structured fields; no narrative model output."""
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    _paragraph(
        doc,
        "济南市低空任务协同分析报告",
        size=_TITLE_SIZE,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )

    _section(doc, "一、任务概述")
    _paragraph(doc, f"分析状态：{data.analysis_status_label or data.analysis_status}")
    _paragraph(doc, f"任务数量：{data.requirement_count}项")
    if not data.requirements:
        _paragraph(doc, "无任务需求记录。")
    for index, req in enumerate(data.requirements, 1):
        _subsection(doc, f"任务{index}：{req.display_name}")
        _requirement_table(doc, req)

    _section(doc, "二、冲突分析结果")
    original = data.history_stages[0] if data.history_stages else None
    final = data.history_stages[-1] if data.history_stages else None
    if original is not None:
        _subsection(doc, "原始分析")
        _field_table(
            doc,
            [
                ("时间维度", original.time_comparison),
                ("高度维度", original.altitude_comparison),
                ("空间维度", original.spatial_comparison),
                ("综合结果", original.conflict_status),
            ],
        )
        for conflict in data.original_conflicts:
            conflict_detail = conflict.explanation or conflict.overlapping_range
            conflict_label = conflict.relation_type_label or _relation_label(conflict.relation_type)
            _paragraph(
                doc,
                f"{conflict_label}：{conflict_detail}",
            )
    elif data.original_conflicts:
        _paragraph(doc, f"原始冲突：{data.original_conflict_count}项。")
    else:
        _paragraph(doc, "原始分析未检出冲突关系。")
    if final is not None:
        _subsection(doc, "最终分析")
        _field_table(
            doc,
            [
                ("时间维度", final.time_comparison),
                ("高度维度", final.altitude_comparison),
                ("空间维度", final.spatial_comparison),
                ("综合结果", final.conflict_status),
            ],
        )

    _section(doc, "三、协调过程记录")
    if not data.history_stages:
        _paragraph(doc, "本次没有可用的结构化协调历史。")
    for stage in data.history_stages:
        _subsection(doc, stage.label)
        for index, req in enumerate(stage.requirements, 1):
            _paragraph(doc, f"任务{index}：{req.display_name}", bold=True)
            _requirement_table(doc, req)
        _field_table(
            doc,
            [
                ("时间比较", stage.time_comparison),
                ("高度比较", stage.altitude_comparison),
                ("空间比较", stage.spatial_comparison),
                ("冲突状态", stage.conflict_status),
            ],
        )
    if data.coordination_actions:
        _subsection(doc, "协调修改记录")
        for action in data.coordination_actions:
            _field_table(
                doc,
                [
                    ("修改字段", action.field_changed),
                    ("修改前", action.before_value),
                    ("修改后", action.after_value),
                    ("结果", action.result_summary),
                ],
            )

    _section(doc, "四、政策依据")
    if not data.policy_evidence:
        _paragraph(doc, "本次分析未形成可直接采用的政策依据。")
    for index, evidence in enumerate(data.policy_evidence, 1):
        _subsection(doc, f"政策依据{index}")
        _paragraph(doc, f"政策文件名称：{evidence.title or '未命名政策文件'}", bold=True)
        _field_table(
            doc,
            [
                ("发布机构", "、".join(evidence.issuing_authorities)),
                ("文号", evidence.document_number or "-"),
                (
                    "定位",
                    _locator_text(
                        evidence.page_start,
                        evidence.page_end,
                        evidence.locator_type,
                    ),
                ),
                ("相关内容：", evidence.excerpt[:600]),
                ("支持状态", evidence.support_status_label),
                ("出处：", evidence.source_url or "-"),
            ],
        )

    _section(doc, "五、风险与待确认事项")
    if data.pending_items:
        for item in data.pending_items:
            _paragraph(doc, f"• {item}")
    else:
        _paragraph(doc, "无待确认事项。")
    _subsection(doc, "说明：")
    _paragraph(doc, _DISCLAIMER)

    _format_all_text(doc)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
