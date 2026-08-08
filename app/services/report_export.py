"""Deterministic Word/Excel report rendering (P1-2).

Takes the analysis result the frontend already holds and renders it as a
``.docx`` (python-docx) or ``.xlsx`` (openpyxl) file. Requirement texts are
resolved server-side from the requirement repository -- the frontend only
carries requirement ids, never requirement bodies.

Honesty rules (same as the rest of the system):

* Pure rendering: no model call, nothing fabricated. Unknown metadata stays
  blank or is flagged for human review.
* Chinese labels are applied only to *known* enum values (``completed`` ->
  ``分析完成``); an unknown value falls back to its raw string -- never a
  guessed label. This mirrors the frontend ``finalStatusLabel`` fallback.
* The footer carries the standard disclaimer: the report is an auxiliary
  analysis aid, not an approval / compliance / safety conclusion.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Protocol, cast
from uuid import UUID

from docx import Document
from docx.document import Document as DocumentClass
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RequirementDraftRecord
from app.schemas.report_export import ReportExportRequest


@dataclass(frozen=True)
class RequirementReportInfo:
    requirement_id: str
    title: str = ""
    description: str = ""


class RequirementReportProvider(Protocol):
    """Resolves requirement ids to report display info (title + description)."""

    async def resolve(self, requirement_ids: Sequence[str]) -> dict[str, RequirementReportInfo]: ...


class SqlAlchemyRequirementReportProvider:
    """Resolves requirement texts from the persistence layer by id."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def resolve(self, requirement_ids: Sequence[str]) -> dict[str, RequirementReportInfo]:
        out: dict[str, RequirementReportInfo] = {}
        for raw_id in requirement_ids:
            try:
                requirement_id = UUID(raw_id)
            except ValueError:
                # Non-UUID ids cannot be looked up; keep them listed, text blank.
                out[raw_id] = RequirementReportInfo(requirement_id=raw_id)
                continue
            record = await self._session.get(RequirementDraftRecord, requirement_id)
            if record is None:
                out[raw_id] = RequirementReportInfo(requirement_id=raw_id)
                continue
            title_value = (
                record.title.get("value") if isinstance(record.title, dict) else record.title
            )
            problem_value = (
                record.business_problem.get("value")
                if isinstance(record.business_problem, dict)
                else record.business_problem
            )
            out[raw_id] = RequirementReportInfo(
                requirement_id=raw_id,
                title=title_value if isinstance(title_value, str) else str(title_value or ""),
                description=(
                    problem_value if isinstance(problem_value, str) else str(problem_value or "")
                ),
            )
        return out


# --------------------------------------------------------------------------- #
# Label maps. Only known enum values are translated; unknown falls back to the
# raw string (honesty-first, never a guessed label).
# --------------------------------------------------------------------------- #
_FINAL_STATUS_LABELS = {
    "completed": "分析完成",
    "waiting_for_human": "待人工确认",
    "needs_more_information": "信息不足",
    "manual_intervention_required": "需人工介入",
    "failed": "分析失败",
}

_RELATION_LABELS = {
    "duplicate": "重复需求",
    "spatial_conflict": "空间冲突",
    "temporal_conflict": "时间冲突",
    "resource_conflict": "资源冲突",
    "responsibility_conflict": "职责冲突",
    "policy_conflict": "政策冲突",
    "dependency": "依赖关系",
    "information_gap": "信息缺失",
    "objective_conflict": "目标冲突",
    "semantic_duplicate": "语义重复",
    "implicit_dependency": "隐含依赖",
    "responsibility_ambiguity": "职责歧义",
    "potential_policy_conflict": "潜在政策冲突",
    "no_relation": "无关系",
    "insufficient_information": "信息不足",
}

_SEVERITY_LABELS = {
    "low": "低",
    "medium": "中",
    "high": "高",
    "critical": "严重",
}

_JUDGMENT_SOURCE_LABELS = {
    "rule": "确定性规则",
    "llm": "语义模型",
    "rule_and_llm": "规则 + 语义",
    "human": "人工",
}

_SUGGESTION_LABELS = {
    "supplement_information": "补充信息",
    "clarify_responsibility": "澄清职责",
    "adjust_time_window": "调整时间窗",
    "adjust_spatial_scope": "调整空间范围",
    "clarify_resource_allocation": "澄清资源分配",
    "add_prerequisites": "增加前置条件",
    "organize_cross_department_review": "组织跨部门评审",
    "request_professional_approval": "提请专业审批",
}

_POLICY_STATUS_LABELS = {
    "draft": "草案",
    "published": "已发布",
    "effective": "有效",
    "amended": "已修订",
    "superseded": "已替代",
    "expired": "已失效",
    "repealed": "已废止",
    "unknown": "未知",
}

_APPLICABILITY_LABELS = {
    "applicable": "适用",
    "not_applicable": "不适用",
    "jurisdiction_mismatch": "地域不匹配",
    "future_effective": "尚未生效",
    "expired": "已失效",
    "uncertain": "不确定",
    "missing_metadata": "元数据缺失",
}


def _label(labels: dict[str, str], value: str | None) -> str:
    if not value:
        return ""
    return labels.get(value, value)


_HONESTY_FOOTER = (
    "声明：本报告由确定性规则与受限语义分析自动生成，仅用于辅助需求工程分析，"
    "不构成任何形式的审批、许可、合规或安全保证结论。所有语义结论与政策适用性"
    "判定均需人工复核确认。"
)


def _set_cjk_font(doc: DocumentClass) -> None:
    """Point the default style at a CJK-capable font (used for Chinese text)."""
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), "Microsoft YaHei")


def _muted(doc: DocumentClass, text: str) -> None:
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x66, 0x73, 0x6F)
    return None


def render_docx(
    request: ReportExportRequest, requirements: dict[str, RequirementReportInfo]
) -> bytes:
    """Render the analysis result as a Word document."""
    doc = Document()
    _set_cjk_font(doc)

    title = doc.add_heading("低空场景需求分析报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _muted(doc, f"分析编号：{request.analysis_id}    生成时间：{request.analyzed_at}")

    # 1. 分析结论
    doc.add_heading("1. 分析结论", level=1)
    doc.add_paragraph(f"最终状态：{_label(_FINAL_STATUS_LABELS, request.final_status)}")
    for note in request.notes or []:
        _muted(doc, f"· {note}")
    if request.engine_versions:
        _muted(
            doc,
            "引擎版本：" + "；".join(f"{k}={v}" for k, v in request.engine_versions.items()),
        )

    # 2. 需求清单
    doc.add_heading("2. 参与分析的需求", level=1)
    if not request.requirement_ids:
        doc.add_paragraph("（无需求标识）")
    else:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        header = table.rows[0].cells
        header[0].text = "需求 ID"
        header[1].text = "标题"
        header[2].text = "业务问题描述"
        for raw_id in request.requirement_ids:
            info = requirements.get(raw_id, RequirementReportInfo(requirement_id=raw_id))
            row = table.add_row().cells
            row[0].text = info.requirement_id
            row[1].text = info.title or "（未获取到正文）"
            row[2].text = info.description or ""

    # 3. 冲突与依赖
    doc.add_heading("3. 冲突与依赖分析", level=1)
    if not request.relations:
        doc.add_paragraph("未检出确定性冲突关系。")
    for relation in request.relations:
        paragraph = doc.add_paragraph()
        run = paragraph.add_run(
            f"{_label(_RELATION_LABELS, relation.relation_type)}"
            f"（严重度 {_label(_SEVERITY_LABELS, relation.severity) or '未知'}）"
        )
        run.bold = True
        req_text = " ↔ ".join(relation.requirement_ids)
        doc.add_paragraph(f"涉及需求：{req_text}")
        if relation.explanation:
            _muted(doc, f"说明：{relation.explanation}")
        if relation.evidence_values:
            _muted(doc, "证据值：" + "；".join(relation.evidence_values))
        if relation.judgment_source:
            _muted(doc, f"判定来源：{_label(_JUDGMENT_SOURCE_LABELS, relation.judgment_source)}")
        if relation.requires_human_review:
            _muted(doc, "⚠ 需人工复核")

    # 4. 问题与建议
    doc.add_heading("4. 问题与协调建议", level=1)
    if request.issues:
        for issue in request.issues:
            paragraph = doc.add_paragraph()
            run = paragraph.add_run(
                f"问题：{_label(_RELATION_LABELS, issue.relation_type)}"
                f"（需求 {issue.requirement_id}）"
            )
            run.bold = True
            if issue.explanation:
                _muted(doc, f"   {issue.explanation}")
    else:
        doc.add_paragraph("未检出需澄清的问题。")
    if request.coordination_suggestions:
        for suggestion in request.coordination_suggestions:
            paragraph = doc.add_paragraph()
            run = paragraph.add_run(
                f"建议：{_label(_SUGGESTION_LABELS, suggestion.suggestion_type)}"
            )
            run.bold = True
            if suggestion.suggested_action:
                _muted(doc, f"   行动：{suggestion.suggested_action}")
            if suggestion.responsible_parties:
                _muted(doc, "   责任方：" + "、".join(suggestion.responsible_parties))

    # 5. 政策证据
    doc.add_heading("5. 政策证据", level=1)
    if not request.policy_evidence:
        doc.add_paragraph("本次分析未引用政策证据。")
    for evidence in request.policy_evidence:
        paragraph = doc.add_paragraph()
        run = paragraph.add_run(evidence.title or "（未命名政策）")
        run.bold = True
        if evidence.document_number:
            _muted(doc, f"文号：{evidence.document_number}")
        if evidence.excerpt:
            _muted(doc, f"摘录：{evidence.excerpt}")
        applicability = _label(_APPLICABILITY_LABELS, evidence.applicability_status)
        if applicability:
            _muted(doc, f"适用性：{applicability}")
        for reason in evidence.applicability_reasons:
            _muted(doc, f"   · {reason}")
        if evidence.effective_from:
            _muted(doc, f"生效日期：{evidence.effective_from}")
        if evidence.locator:
            _muted(doc, f"定位：{evidence.locator}")
        if evidence.requires_human_review:
            _muted(doc, "⚠ 需人工复核")

    # 6. 附录
    doc.add_heading("6. 附录", level=1)
    review = request.evidence_review
    if review is not None:
        doc.add_paragraph(
            f"政策证据复核：适用 {review.applicable} · "
            f"不确定 {review.uncertain} · 驳回 {review.rejected}"
        )
    doc.add_paragraph(_HONESTY_FOOTER)

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _write_xlsx_rows(ws: Worksheet, rows: list[list[object]]) -> None:
    for row in rows:
        ws.append(list(row))


def render_xlsx(
    request: ReportExportRequest, requirements: dict[str, RequirementReportInfo]
) -> bytes:
    """Render the analysis result as an Excel workbook."""
    workbook = Workbook()

    # Sheet 1: 分析概要
    summary = cast(Worksheet, workbook.active)
    summary.title = "分析概要"
    _write_xlsx_rows(
        summary,
        [
            ["低空场景需求分析报告", ""],
            ["分析编号", request.analysis_id],
            ["生成时间", request.analyzed_at],
            ["最终状态", _label(_FINAL_STATUS_LABELS, request.final_status)],
            ["参与需求数", len(request.requirement_ids)],
        ],
    )
    if request.notes:
        for note in request.notes:
            _write_xlsx_rows(summary, [["备注", note]])
    if request.evidence_review is not None:
        review = request.evidence_review
        _write_xlsx_rows(
            summary,
            [
                ["政策证据复核：适用", review.applicable],
                ["政策证据复核：不确定", review.uncertain],
                ["政策证据复核：驳回", review.rejected],
            ],
        )
    summary.column_dimensions["A"].width = 32
    summary.column_dimensions["B"].width = 80

    # Sheet 2: 需求清单
    requirements_sheet = cast(Worksheet, workbook.create_sheet("需求清单"))
    _write_xlsx_rows(requirements_sheet, [["需求 ID", "标题", "业务问题描述"]])
    for raw_id in request.requirement_ids:
        info = requirements.get(raw_id, RequirementReportInfo(requirement_id=raw_id))
        _write_xlsx_rows(
            requirements_sheet,
            [[info.requirement_id, info.title or "（未获取到正文）", info.description]],
        )
    requirements_sheet.column_dimensions["A"].width = 40
    requirements_sheet.column_dimensions["B"].width = 40
    requirements_sheet.column_dimensions["C"].width = 60

    # Sheet 3: 冲突与依赖
    relations_sheet = cast(Worksheet, workbook.create_sheet("冲突与依赖"))
    _write_xlsx_rows(
        relations_sheet,
        [["关系类型", "严重度", "需求A", "需求B", "说明", "判定来源", "证据值", "需人工复核"]],
    )
    for relation in request.relations:
        pair = list(relation.requirement_ids) + [""] * (2 - len(relation.requirement_ids))
        _write_xlsx_rows(
            relations_sheet,
            [
                [
                    _label(_RELATION_LABELS, relation.relation_type),
                    _label(_SEVERITY_LABELS, relation.severity),
                    pair[0],
                    pair[1],
                    relation.explanation,
                    _label(_JUDGMENT_SOURCE_LABELS, relation.judgment_source),
                    "；".join(relation.evidence_values),
                    "是" if relation.requires_human_review else "",
                ]
            ],
        )
    relations_sheet.column_dimensions["A"].width = 18
    relations_sheet.column_dimensions["E"].width = 60

    # Sheet 4: 政策证据
    evidence_sheet = cast(Worksheet, workbook.create_sheet("政策证据"))
    _write_xlsx_rows(
        evidence_sheet,
        [
            [
                "政策",
                "文号",
                "摘录",
                "适用性",
                "生效日期",
                "定位",
                "证据 ID",
                "需人工复核",
            ]
        ],
    )
    for evidence in request.policy_evidence:
        _write_xlsx_rows(
            evidence_sheet,
            [
                [
                    evidence.title,
                    evidence.document_number or "",
                    evidence.excerpt or "",
                    _label(_APPLICABILITY_LABELS, evidence.applicability_status),
                    evidence.effective_from or "",
                    evidence.locator or "",
                    evidence.evidence_id,
                    "是" if evidence.requires_human_review else "",
                ]
            ],
        )
    evidence_sheet.column_dimensions["A"].width = 36
    evidence_sheet.column_dimensions["C"].width = 60

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
