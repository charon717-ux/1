"""Word (.docx) renderer for the competition delivery export.

Takes ``DeliveryExportData`` and renders a professional Chinese report document.
Pure deterministic rendering — no model calls, no policy searches.

Report structure (政务/咨询报告风格):
1. Cover / title
2. Analysis overview
3. Original requirements (table)
4. Original conflict analysis
5. Coordination / modification records
6. Final coordination plan
7. Policy evidence
8. Pending items & boundary notes
9. System notes & disclaimer
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO

from docx import Document
from docx.document import Document as DocumentClass
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from app.schemas.delivery_export import (
    DeliveryExportData,
    ExportConflict,
    ExportCoordinationAction,
    ExportEvidence,
    ExportRequirement,
)

# ---------------------------------------------------------------------------
# Style constants
# ---------------------------------------------------------------------------
_CJK_FONT = "Microsoft YaHei"
_BODY_SIZE = Pt(10.5)
_TITLE_SIZE = Pt(16)
_H1_SIZE = Pt(14)
_H2_SIZE = Pt(12)
_MUTED_COLOR = RGBColor(0x66, 0x73, 0x6F)
_DISCLAIMER = (
    "声明：本报告由低空跨部门需求协同分析系统基于当前输入任务、"
    "结构化冲突规则及政策知识库自动生成。自动分析结果用于需求协调和辅助决策，"
    "不替代主管部门审批或正式法律意见。任务约束冲突解除不代表已完成飞行审批"
    "或最终具备运行许可。所有政策适用性判定均需人工复核确认。"
)


def _set_cjk_font(doc: DocumentClass) -> None:
    """Configure the default style for Chinese text rendering."""
    normal = doc.styles["Normal"]
    normal.font.name = _CJK_FONT
    normal.font.size = _BODY_SIZE
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), _CJK_FONT)

    # Also configure heading styles
    for level, size in [(1, _H1_SIZE), (2, _H2_SIZE)]:
        style = doc.styles[f"Heading {level}"]
        style.font.name = _CJK_FONT
        style.font.size = size
        style.font.bold = True
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()
        rfonts.set(qn("w:eastAsia"), _CJK_FONT)


def _muted(doc: DocumentClass, text: str) -> None:
    """Add a muted (smaller, gray) paragraph."""
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(9)
    run.font.color.rgb = _MUTED_COLOR


def _add_table_header(table, headers: list[str]) -> None:
    """Set bold header row on a newly created table."""
    header_cells = table.rows[0].cells
    for i, text in enumerate(headers):
        header_cells[i].text = text
        for paragraph in header_cells[i].paragraphs:
            for run in paragraph.runs:
                run.bold = True
                run.font.size = Pt(9)


def _add_table_row(table, values: list[str]) -> None:
    """Add a data row to a table."""
    row = table.add_row().cells
    for i, text in enumerate(values):
        row[i].text = text


def _relation_label(relation_type: str) -> str:
    """Map a relation type to a Chinese label."""
    labels: dict[str, str] = {
        "temporal_conflict": "时间冲突",
        "spatial_conflict": "空间冲突",
        "resource_conflict": "资源冲突",
        "responsibility_conflict": "职责冲突",
        "policy_conflict": "政策冲突",
        "objective_conflict": "目标冲突",
        "information_gap": "信息缺失",
        "duplicate": "重复需求",
        "dependency": "依赖关系",
    }
    return labels.get(relation_type, relation_type)


def _status_badge(status: str) -> str:
    """Map status to a Chinese badge."""
    badges: dict[str, str] = {
        "active": "存在",
        "resolved": "已解除",
        "original": "原始",
    }
    return badges.get(status, status)


def render_delivery_docx(data: DeliveryExportData) -> bytes:
    """Render a competition delivery Word report from structured export data."""
    doc = Document()
    _set_cjk_font(doc)

    # --- Page margins ---
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.2)
        section.right_margin = Inches(1.2)

    # =====================================================================
    # Cover / Title
    # =====================================================================
    title = doc.add_heading("济南市低空跨部门任务协同分析报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle_items: list[str] = [
        f"生成时间：{data.generated_at.strftime('%Y年%m月%d日 %H:%M')}",
        f"会话编号：{data.conversation_id[:12]}",
    ]
    if data.jurisdiction:
        label = "济南市" if data.jurisdiction == "jinan" else data.jurisdiction
        subtitle_items.append(f"分析区域：{label}")

    for item in subtitle_items:
        _muted(doc, item)
    doc.add_paragraph()

    # =====================================================================
    # 1. Analysis Overview
    # =====================================================================
    doc.add_heading("1. 分析概述", level=1)

    dept_text = "、".join(data.departments) if data.departments else "未指定"
    overview_lines = [
        f"本次分析共涉及{data.requirement_count}项低空任务，"
        f"涉及部门：{dept_text}。",
        (
            f"系统基于时间、高度和空间约束完成冲突分析，"
            f"检出原始冲突{data.original_conflict_count}项，"
            f"通过{data.coordination_count}轮协调调整形成最终方案。"
            if data.coordination_count > 0
            else "系统基于时间、高度和空间约束完成冲突分析。"
        ),
        f"当前分析状态：{data.analysis_status_label}。",
        f"政策证据数量：{data.evidence_count}条。" if data.evidence_count > 0 else "",
        f"待确认事项：{len(data.pending_items)}项。" if data.pending_items else "",
    ]
    for line in overview_lines:
        if line:
            doc.add_paragraph(line)

    # =====================================================================
    # 2. Original Requirements
    # =====================================================================
    doc.add_heading("2. 原始任务需求", level=1)

    # Recording Blocker Fix: this section must show the INITIAL requirements
    # (before any coordination), not the final ones. Falls back to the final
    # list for single-snapshot (legacy) states where no original was recorded.
    original_reqs = data.original_requirements or data.requirements

    if not original_reqs:
        doc.add_paragraph("（无任务需求记录）")
    else:
        req_headers = [
            "需求ID", "部门/主体", "任务类型", "日期",
            "开始时间", "结束时间", "区域", "最低高度", "最高高度",
        ]
        table = doc.add_table(rows=1, cols=len(req_headers))
        table.style = "Table Grid"
        _add_table_header(table, req_headers)

        for req in original_reqs:
            alt_min = f"{req.min_altitude_m:.0f}m" if req.min_altitude_m is not None else ""
            alt_max = f"{req.max_altitude_m:.0f}m" if req.max_altitude_m is not None else ""
            if req.altitude_description:
                alt_display = req.altitude_description
            elif alt_min and alt_max and alt_min == alt_max:
                alt_display = f"{alt_min}"
            elif alt_min and alt_max:
                alt_display = f"{alt_min}-{alt_max}"
            elif alt_max:
                alt_display = f"≤{alt_max}"
            else:
                alt_display = ""
            _add_table_row(
                table,
                [
                    str(req.index + 1),
                    req.department,
                    req.task_type,
                    req.date_text,
                    req.start_time,
                    req.end_time,
                    req.area,
                    alt_min,
                    alt_max,
                ],
            )

    # =====================================================================
    # 3. Original Conflict Analysis
    # =====================================================================
    doc.add_heading("3. 原始冲突分析", level=1)

    if not data.original_conflicts:
        doc.add_paragraph("未检出原始冲突关系。")
    else:
        for conflict in data.original_conflicts:
            para = doc.add_paragraph()
            run = para.add_run(
                f"{_relation_label(conflict.relation_type)}"
                f"（状态：{_status_badge(conflict.status)}）"
            )
            run.bold = True
            req_text = " ↔ ".join(str(r) for r in conflict.requirement_ids)
            doc.add_paragraph(f"涉及需求：需求{req_text}")
            if conflict.overlapping_range:
                _muted(doc, f"重叠范围：{conflict.overlapping_range}")
            if conflict.explanation:
                _muted(doc, f"判断依据：{conflict.explanation[:500]}")

    # =====================================================================
    # 4. Coordination / Modification Records
    # =====================================================================
    doc.add_heading("4. 协调修改记录", level=1)

    if not data.coordination_actions:
        doc.add_paragraph("本次分析过程中未发生任务修改。")
    else:
        for i, action in enumerate(data.coordination_actions, 1):
            doc.add_heading(f"协调 {i}", level=2)
            doc.add_paragraph(f"修改字段：{action.field_changed}")
            doc.add_paragraph(f"修改前：{action.before_value}")
            doc.add_paragraph(f"修改后：{action.after_value}")
            if action.result_summary:
                _muted(doc, f"结果：{action.result_summary}")

    # =====================================================================
    # 5. Final Coordination Plan
    # =====================================================================
    doc.add_heading("5. 最终协调方案", level=1)

    if not data.requirements:
        doc.add_paragraph("（无最终方案数据）")
    else:
        # Final requirements table
        final_headers = [
            "需求ID", "部门", "任务类型", "日期",
            "开始时间", "结束时间", "最低高度", "最高高度", "高度描述",
        ]
        table = doc.add_table(rows=1, cols=len(final_headers))
        table.style = "Table Grid"
        _add_table_header(table, final_headers)

        for req in data.requirements:
            alt_min = f"{req.min_altitude_m:.0f}m" if req.min_altitude_m is not None else "-"
            alt_max = f"{req.max_altitude_m:.0f}m" if req.max_altitude_m is not None else "-"
            _add_table_row(
                table,
                [
                    str(req.index + 1),
                    req.department,
                    req.task_type,
                    req.date_text,
                    req.start_time,
                    req.end_time,
                    alt_min,
                    alt_max,
                    req.altitude_description or "",
                ],
            )

        doc.add_paragraph()
        doc.add_heading("冲突解除状态", level=2)
        if data.final_conflicts:
            for c in data.final_conflicts:
                line = f"原始{_relation_label(c.relation_type)}：{_status_badge(c.status)}"
                doc.add_paragraph(line)
        elif data.original_conflicts:
            for c in data.original_conflicts:
                line = f"原始{_relation_label(c.relation_type)}：已解除"
                doc.add_paragraph(line)
        else:
            doc.add_paragraph("无原始冲突，当前任务约束无冲突。")

        doc.add_heading("运行合规性说明", level=2)
        doc.add_paragraph(
            "当前已知任务约束下，系统已完成结构化冲突分析。"
            "任务约束冲突解除不代表已完成飞行审批或最终具备运行许可。"
            "实际运行还需满足空域使用审批、飞行安全管理、"
            "运营主体资质、保险等法规要求。"
        )

    # =====================================================================
    # 6. Policy Evidence
    # =====================================================================
    doc.add_heading("6. 政策依据", level=1)

    if not data.policy_evidence:
        doc.add_paragraph("本次分析未检索到适用的政策证据。")
    else:
        ev_headers = [
            "层级", "政策文件", "发布机构", "证据摘要",
            "页码/定位", "支持状态",
        ]
        table = doc.add_table(rows=1, cols=len(ev_headers))
        table.style = "Table Grid"
        _add_table_header(table, ev_headers)

        for ev in data.policy_evidence:
            locator = ""
            if ev.page_start is not None:
                locator = f"第{ev.page_start}页"
                if ev.page_end and ev.page_end != ev.page_start:
                    locator += f"-{ev.page_end}页"
            elif ev.locator_type and ev.locator_type != "unavailable":
                locator = ev.locator_type

            excerpt = ev.excerpt[:200] if ev.excerpt else ""

            _add_table_row(
                table,
                [
                    ev.level or "-",
                    ev.title or "（未命名政策文件）",
                    "、".join(ev.issuing_authorities) if ev.issuing_authorities else "-",
                    excerpt,
                    locator or "-",
                    ev.support_status,
                ],
            )

    # =====================================================================
    # 7. Pending Items & Boundary Notes
    # =====================================================================
    doc.add_heading("7. 待确认事项与边界说明", level=1)

    if data.pending_items:
        for item in data.pending_items:
            doc.add_paragraph(f"· {item}", style="List Bullet")
    else:
        doc.add_paragraph("当前无未解决的待确认事项。")

    doc.add_paragraph(
        "以下事项超出当前分析范围，属于实际运行中需另行确认的内容："
    )
    boundary_items = [
        "具体运行空域及航线/作业点坐标",
        "实际飞行审批状态",
        "运行主体资质及保险",
        "地方专项运行规定及临时空域管理措施",
        "通信、导航、监视基础设施保障条件",
    ]
    for item in boundary_items:
        doc.add_paragraph(f"· {item}", style="List Bullet")

    # =====================================================================
    # 8. System Notes
    # =====================================================================
    doc.add_heading("8. 系统说明", level=1)
    doc.add_paragraph(
        "本报告由低空跨部门需求协同分析系统基于当前输入任务、"
        "结构化冲突规则及政策知识库自动生成。系统通过确定性规则引擎"
        "和受限语义分析模型对任务的时间、高度、空间等约束进行结构化"
        "对比，检出潜在冲突并提出协调建议。"
    )
    doc.add_paragraph(
        "自动分析结果用于需求协调和辅助决策，不替代主管部门审批"
        "或正式法律意见。所有政策引用均来源于系统内置知识库，"
        "其适用性需由专业人员结合实际运行条件进行复核。"
    )

    _muted(doc, _DISCLAIMER)

    # --- Save ---
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
