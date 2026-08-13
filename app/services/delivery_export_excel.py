"""Excel (.xlsx) renderer for the competition delivery export.

Takes ``DeliveryExportData`` and renders a multi-sheet Excel workbook.
Pure deterministic rendering — no model calls, no policy searches.

Sheets:
1. 任务需求清单 — requirement details with typed columns
2. 冲突与协调记录 — conflicts and coordination actions
3. 政策证据 — policy evidence references
4. 待确认事项 — pending items (if available)
"""

from __future__ import annotations

from io import BytesIO
from typing import Any, cast

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, borders
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.schemas.delivery_export import DeliveryExportData

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------
_HEADER_FONT = Font(bold=True, size=11)
_HEADER_FILL = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")
_STATUS_GREEN = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
_STATUS_YELLOW = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
_STATUS_RED = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
_WRAP_ALIGN = Alignment(wrap_text=True, vertical="top")
_THIN_BORDER = borders.Border(
    left=borders.Side(style="thin"),
    right=borders.Side(style="thin"),
    top=borders.Side(style="thin"),
    bottom=borders.Side(style="thin"),
)


def _style_header(ws: Worksheet, headers: list[str]) -> None:
    """Apply header styling to the first row."""
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.value = header
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = _THIN_BORDER


def _auto_width(ws: Worksheet, min_width: int = 10, max_width: int = 50) -> None:
    """Set reasonable column widths based on content."""
    for col_idx in range(1, ws.max_column + 1):
        max_len = min_width
        for row_idx in range(1, min(ws.max_row + 1, 200)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val:
                # Rough CJK width estimate: each CJK char ≈ 2 ASCII chars
                text = str(val)
                char_len = sum(2 if ord(c) > 127 else 1 for c in text)
                max_len = max(max_len, char_len)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 2, max_width)


def _status_fill(status: str) -> PatternFill | None:
    """Light color coding for status cells."""
    if status in ("resolved", "已解除", "completed"):
        return _STATUS_GREEN
    if status in ("active", "存在", "pending"):
        return _STATUS_YELLOW
    return None


def _write_rows(ws: Worksheet, rows: list[list[object]], start_row: int = 2) -> None:
    """Write data rows with border and wrap alignment."""
    for row_idx, row_data in enumerate(rows, start_row):
        for col_idx, value in enumerate(row_data, 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.value = cast(Any, value)
            cell.border = _THIN_BORDER
            cell.alignment = _WRAP_ALIGN


# =====================================================================
# Main render function
# =====================================================================


def render_delivery_xlsx(data: DeliveryExportData) -> bytes:
    """Render a competition delivery Excel workbook from structured export data."""
    wb = Workbook()

    # ===== Sheet 1: 任务需求清单 (final) =====
    _build_requirements_sheet(wb, data)

    # ===== Sheet 1b: 原始任务需求 (INITIAL, before coordination) =====
    if data.original_requirements:
        _build_original_requirements_sheet(wb, data)

    # ===== Sheet 1c: Original / Update1 / Update2 / Final history =====
    if data.history_stages:
        _build_history_sheet(wb, data)

    # ===== Sheet 2: 冲突与协调记录 =====
    _build_conflicts_sheet(wb, data)

    # ===== Sheet 3: 政策证据 =====
    _build_evidence_sheet(wb, data)

    # ===== Sheet 4: 待确认事项 (if available) =====
    if data.pending_items:
        _build_pending_sheet(wb, data)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _build_requirements_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Sheet 1: 任务需求清单"""
    ws = cast(Worksheet, wb.active)
    ws.title = "任务需求清单"

    headers = [
        "序号",
        "部门",
        "任务类型",
        "区域",
        "日期",
        "开始时间",
        "结束时间",
        "最低高度(m)",
        "最高高度(m)",
        "高度描述",
        "原始文本",
        "是否最终方案",
        "任务名称",
    ]
    _style_header(ws, headers)

    rows: list[list[object]] = []
    for req in data.requirements:
        rows.append(
            [
                req.index + 1,
                req.department,
                req.task_type,
                req.area,
                req.date_text,
                req.start_time,
                req.end_time,
                req.min_altitude_m,
                req.max_altitude_m,
                req.altitude_description,
                req.original_text[:500],
                "是" if req.is_final else "",
                req.display_name,
            ]
        )

    _write_rows(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _auto_width(ws)


def _build_original_requirements_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Sheet 1b: 原始任务需求 — INITIAL state before any coordination."""
    ws: Worksheet = wb.create_sheet("原始任务需求")

    headers = [
        "序号",
        "部门",
        "任务类型",
        "区域",
        "日期",
        "开始时间",
        "结束时间",
        "最低高度(m)",
        "最高高度(m)",
        "高度描述",
        "原始文本",
        "任务名称",
    ]
    _style_header(ws, headers)

    rows: list[list[object]] = []
    for req in data.original_requirements:
        rows.append(
            [
                req.index + 1,
                req.department,
                req.task_type,
                req.area,
                req.date_text,
                req.start_time,
                req.end_time,
                req.min_altitude_m,
                req.max_altitude_m,
                req.altitude_description,
                req.original_text[:500],
                req.display_name,
            ]
        )

    _write_rows(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _auto_width(ws)


def _build_conflicts_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Sheet 2: 冲突与协调记录"""
    ws: Worksheet = wb.create_sheet("冲突与协调记录")

    # --- Conflict section ---
    headers_conflict = [
        "冲突类型",
        "涉及任务",
        "严重度",
        "重叠范围",
        "判断依据",
        "原始状态",
    ]
    _style_header(ws, headers_conflict)

    conflict_rows: list[list[object]] = []
    for c in data.original_conflicts:
        conflict_rows.append(
            [
                c.relation_type_label,
                " ↔ ".join(c.requirement_display_names),
                c.severity_label,
                c.overlapping_range,
                c.explanation[:300],
                c.status_label,
            ]
        )

    _write_rows(ws, conflict_rows)

    # --- Coordination section ---
    start_row = len(conflict_rows) + 4
    coord_headers = [
        "协调轮次",
        "修改字段",
        "修改前",
        "修改后",
        "结果说明",
    ]

    # Write coordination section header
    coord_label_cell = ws.cell(row=start_row, column=1)
    coord_label_cell.value = "协调修改记录"
    coord_label_cell.font = Font(bold=True, size=12)
    start_row += 1

    for col_idx, h in enumerate(coord_headers, 1):
        cell = ws.cell(row=start_row, column=col_idx)
        cell.value = h
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _THIN_BORDER

    coord_rows: list[list[object]] = []
    for i, action in enumerate(data.coordination_actions, 1):
        coord_rows.append(
            [
                i,
                action.field_changed,
                action.before_value,
                action.after_value,
                action.result_summary,
            ]
        )

    _write_rows(ws, coord_rows, start_row=start_row + 1)

    # --- Final status section ---
    final_start = start_row + len(coord_rows) + 3
    ws.cell(row=final_start, column=1).value = "最终冲突状态"
    ws.cell(row=final_start, column=1).font = Font(bold=True, size=12)
    ws.cell(row=final_start + 1, column=1).value = (
        f"原始冲突{data.original_conflict_count}项，"
        f"最终冲突{data.final_conflict_count}项，"
        f"协调{data.coordination_count}轮"
    )

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _auto_width(ws)


def _build_history_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Compact four-stage view built from immutable structured snapshots."""
    ws: Worksheet = wb.create_sheet("协调状态历史")
    headers = [
        "阶段",
        "部门",
        "任务类型",
        "日期",
        "开始时间",
        "结束时间",
        "最高高度(m)",
        "区域",
        "时间比较",
        "高度比较",
        "空间比较",
        "冲突数量",
        "综合冲突状态",
        "任务名称",
    ]
    _style_header(ws, headers)
    rows: list[list[object]] = []
    for stage in data.history_stages:
        for index, req in enumerate(stage.requirements):
            rows.append(
                [
                    stage.label if index == 0 else "",
                    req.department,
                    req.task_type,
                    req.date_text,
                    req.start_time,
                    req.end_time,
                    req.max_altitude_m,
                    req.area,
                    stage.time_comparison,
                    stage.altitude_comparison,
                    stage.spatial_comparison,
                    stage.conflict_count,
                    stage.conflict_status,
                    req.display_name,
                ]
            )
    _write_rows(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = [12, 16, 16, 13, 11, 11, 13, 24, 22, 22, 28, 10, 34, 30]
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    for row in range(2, ws.max_row + 1):
        ws.row_dimensions[row].height = 48


def _build_evidence_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Sheet 3: 政策证据"""
    ws: Worksheet = wb.create_sheet("政策证据")

    headers = [
        "政策名称",
        "支持状态",
        "摘要",
        "出处",
    ]
    _style_header(ws, headers)

    rows: list[list[object]] = []
    for ev in data.policy_evidence:
        rows.append(
            [
                ev.title,
                ev.support_status_label,
                _compact_summary(ev.excerpt),
                ev.source_url or "",
            ]
        )

    _write_rows(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = [34, 22, 48, 42]
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    for row in range(2, ws.max_row + 1):
        ws.row_dimensions[row].height = 60


def _compact_summary(value: str, max_chars: int = 180) -> str:
    compact = " ".join(value.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 1].rstrip() + "…"


def _build_pending_sheet(wb: Workbook, data: DeliveryExportData) -> None:
    """Sheet 4: 待确认事项 (optional)"""
    ws: Worksheet = wb.create_sheet("待确认事项")

    headers = ["序号", "事项描述", "状态"]
    _style_header(ws, headers)

    rows: list[list[object]] = []
    for i, item in enumerate(data.pending_items, 1):
        rows.append([i, item, "待确认"])

    _write_rows(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _auto_width(ws)
