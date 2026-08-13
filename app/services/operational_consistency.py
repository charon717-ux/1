"""Deterministic consistency views over structured analysis/state.

Dimension overlap is intentionally independent from the frozen composite
conflict taxonomy. This module never creates a conflict relation.
"""

from __future__ import annotations

import re
from datetime import time
from typing import Any

from app.domain.comparison import (
    altitude_interval,
    clock_ranges_overlap,
    normalize_name,
)
from app.schemas.answer_context import DimensionComparison
from app.schemas.conversation_state import ConversationState, PersistedPolicyEvidence

JsonObject = dict[str, Any]


def compare_snapshot_dimensions(snapshot: JsonObject) -> DimensionComparison:
    requirements = snapshot.get("normalized_requirements", []) or []
    relations = [
        relation
        for relation in (snapshot.get("merged_relations", []) or [])
        if isinstance(relation, dict)
        and relation.get("relation_type")
        not in {"information_gap", "dependency", "implicit_dependency"}
    ]
    if len(requirements) < 2:
        return DimensionComparison(
            composite_conflict=bool(relations),
            composite_relation_count=len(relations),
        )

    left, right = requirements[0], requirements[1]
    left_start, left_end = _clock_range(left)
    right_start, right_end = _clock_range(right)
    time_overlap = clock_ranges_overlap(left_start, left_end, right_start, right_end)
    overlap_range = _clock_intersection(left_start, left_end, right_start, right_end)

    left_alt = _altitude_interval(left)
    right_alt = _altitude_interval(right)
    altitude_overlap, altitude_range = _interval_overlap(left_alt, right_alt)

    spatial_overlap, spatial_description = _spatial_overlap(left, right)
    return DimensionComparison(
        time_overlap=time_overlap,
        time_overlap_range=overlap_range,
        altitude_overlap=altitude_overlap,
        altitude_overlap_range=altitude_range,
        spatial_overlap=spatial_overlap,
        spatial_description=spatial_description,
        composite_conflict=bool(relations),
        composite_relation_count=len(relations),
    )


def render_history_summary(state: ConversationState) -> str:
    snapshots = list(state.analysis_snapshots)
    if not snapshots and state.last_analysis_snapshot:
        snapshots = [state.last_analysis_snapshot]
    if not snapshots:
        return "当前没有可用于整理变更历史的结构化分析记录。"

    initial = snapshots[0]
    final = snapshots[-1]
    initial_reqs = initial.get("normalized_requirements", []) or []
    final_reqs = final.get("normalized_requirements", []) or []
    initial_reqs = _requirements_in_original_order(state, initial_reqs)
    final_reqs = _requirements_in_original_order(state, final_reqs)
    initial_cmp = compare_snapshot_dimensions(initial)
    final_cmp = compare_snapshot_dimensions(final)
    lines = ["Original（原始方案）：", *_requirement_lines(initial_reqs)]
    lines.append("原始维度比较：" + _comparison_text(initial_cmp))

    for index, snapshot in enumerate(snapshots[1:], start=1):
        if index == 1:
            label = "Update 1（第一次协调修改）"
        elif index == 2:
            label = "Update 2（第二次协调修改）"
        else:
            label = f"Update {index}（第{index}次协调修改）"
        previous = snapshots[index - 1].get("normalized_requirements", []) or []
        current = snapshot.get("normalized_requirements", []) or []
        previous = _requirements_in_original_order(state, previous)
        current = _requirements_in_original_order(state, current)
        changes = _requirement_changes(previous, current)
        lines.append(f"{label}：" + ("；".join(changes) if changes else "结构化参数未发生变化"))
        lines.append("调整后维度比较：" + _comparison_text(compare_snapshot_dimensions(snapshot)))

    lines.extend(["Final（最终方案）：", *_requirement_lines(final_reqs)])
    if final_cmp.spatial_overlap is True:
        lines.append("最终两项任务仍位于同一作业区域。")
    lines.append(
        "最终综合运行冲突："
        + (
            f"已形成（engine relation {final_cmp.composite_relation_count} 项）"
            if final_cmp.composite_conflict
            else "未形成（engine relation 0 项）"
        )
        + "。"
    )
    return "\n".join(lines)


def render_policy_answer(
    evidence: list[PersistedPolicyEvidence], *, jurisdiction: str | None = None
) -> str:
    if not evidence:
        return "事实：本轮未检索到可采用的政策证据。\n待确认：当前无法据此形成政策结论。"
    scope = _jurisdiction_scope_label(jurisdiction)
    scope_text = f"在{scope}及上位政策范围内" if scope else ""
    lines = [f"事实：本轮{scope_text}检索并采用 {len(evidence)} 份可追溯资料："]
    for index, item in enumerate(evidence, start=1):
        metadata = []
        if item.issuer:
            metadata.append(f"发布单位：{item.issuer}")
        if item.document_number:
            metadata.append(f"文号：{item.document_number}")
        if item.jurisdiction:
            metadata.append(
                f"适用层级：{_jurisdiction_scope_label(item.jurisdiction) or item.jurisdiction}"
            )
        if item.locator:
            metadata.append(f"定位：{item.locator}")
        if item.source_url:
            metadata.append(f"出处：{item.source_url}")
        lines.append(f"{index}. 《{item.title}》")
        if metadata:
            lines.append("；".join(metadata) + "。")
        lines.append(f"检索原文摘要：{item.evidence_summary or '当前结构化证据未提供摘要。'}")
        lines.append(f"支持状态：{_support_status_label(item.support_status)}。")
    lines.append(
        "推断：上述资料可作为与当前任务相关的政策背景；不能据此扩写为资料原文未明确载明的错峰、分层或审批规则。"
    )
    lines.append(
        "待确认：当前证据不能证明具体协调方案已获批准、空域可用或完全合规，正式结论仍需核对适用原文并履行相应程序。"
    )
    return "\n".join(lines)


def _jurisdiction_scope_label(value: str | None) -> str:
    if not value:
        return ""
    normalized = value.strip().lower()
    if normalized in {"jinan", "济南", "济南市"}:
        return "济南市"
    if normalized in {"shandong", "山东", "山东省"}:
        return "山东省"
    if normalized in {"national", "国家", "全国"}:
        return "国家"
    return value.strip()


def _support_status_label(status: str) -> str:
    return {
        "applicable": "已验证支持关系",
        "supported": "已验证支持关系",
        "partially_supported": "部分支持关系",
        "unverifiable": "未直接验证支持关系",
        "uncertain": "待人工确认支持关系",
        "not_applicable": "未形成支持关系",
        "unsupported": "未形成支持关系",
    }.get(status.strip().lower(), "待人工确认支持关系")


def _clock_range(requirement: JsonObject) -> tuple[time | None, time | None]:
    window = requirement.get("time_window") or {}
    return _parse_time(window.get("start_time")), _parse_time(window.get("end_time"))


def _parse_time(value: object) -> time | None:
    if not value:
        return None
    match = re.search(r"(\d{1,2}):(\d{2})", str(value))
    return time(int(match.group(1)), int(match.group(2))) if match else None


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _clock_intersection(*values: time | None) -> str | None:
    if any(value is None for value in values):
        return None
    left_start, left_end, right_start, right_end = values
    assert left_start and left_end and right_start and right_end
    start = max(_minutes(left_start), _minutes(right_start))
    end = min(_minutes(left_end), _minutes(right_end))
    if start >= end:
        return None
    return f"{start // 60:02d}:{start % 60:02d}–{end // 60:02d}:{end % 60:02d}"


def _altitude_interval(requirement: JsonObject) -> tuple[float | None, float | None] | None:
    parsed = altitude_interval(str(item) for item in (requirement.get("constraints") or []))
    return parsed


def _interval_overlap(
    left: tuple[float | None, float | None] | None,
    right: tuple[float | None, float | None] | None,
) -> tuple[bool | None, str | None]:
    if left is None or right is None:
        return None, None
    lo = max(left[0] or 0.0, right[0] or 0.0)
    hi = min(left[1] or float("inf"), right[1] or float("inf"))
    if lo > hi:
        return False, None
    return True, f"{lo:g}–{hi:g}m"


def _spatial_overlap(left: JsonObject, right: JsonObject) -> tuple[bool | None, str | None]:
    left_scope = left.get("spatial_scope") or {}
    right_scope = right.get("spatial_scope") or {}
    left_codes = set(left_scope.get("region_codes") or []) - {"unknown"}
    right_codes = set(right_scope.get("region_codes") or []) - {"unknown"}
    if left_codes and right_codes and left_codes & right_codes:
        return True, left_scope.get("description") or right_scope.get("description")
    left_desc = normalize_name(str(left_scope.get("description") or ""))
    right_desc = normalize_name(str(right_scope.get("description") or ""))
    if not left_desc or not right_desc:
        return None, None
    same_area_markers = ("同一", "相同", "同一区域", "同一作业区域")
    if any(marker in str(left_scope.get("description") or "") for marker in same_area_markers):
        return True, right_scope.get("description") or left_scope.get("description")
    if any(marker in str(right_scope.get("description") or "") for marker in same_area_markers):
        return True, left_scope.get("description") or right_scope.get("description")
    if left_desc == right_desc or left_desc in right_desc or right_desc in left_desc:
        return True, left_scope.get("description") or right_scope.get("description")
    return False, None


def _requirement_lines(requirements: list[JsonObject]) -> list[str]:
    lines = []
    for index, requirement in enumerate(requirements[:2], start=1):
        start, end = _clock_range(requirement)
        clock = (
            f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}" if start and end else "时间待确认"
        )
        altitude = (
            "、".join(str(item) for item in (requirement.get("constraints") or [])) or "高度待确认"
        )
        area = (requirement.get("spatial_scope") or {}).get("description") or "区域待确认"
        display_name = _requirement_display_name(requirement)
        lines.append(f"{index}. {display_name}：{clock}；{altitude}；{area}")
    return lines


def _requirements_in_original_order(
    state: ConversationState,
    requirements: list[JsonObject],
) -> list[JsonObject]:
    """Order a snapshot by the immutable original user-input sequence."""
    order: dict[str, int] = {}
    for extracted in sorted(state.requirements, key=lambda item: item.index):
        for requirement in requirements:
            department = str(requirement.get("department") or "")
            if department and department in extracted.original_text:
                order.setdefault(department, extracted.index)
    return [
        requirement
        for _, requirement in sorted(
            enumerate(requirements),
            key=lambda item: order.get(
                str(item[1].get("department") or ""),
                len(order) + item[0],
            ),
        )
    ]


def _requirement_display_name(requirement: JsonObject) -> str:
    department = str(requirement.get("department") or "相关部门").strip()
    task_type = str(requirement.get("scenario_type") or "").strip()
    searchable = f"{task_type} {requirement.get('raw_text') or ''} {department}"
    if not task_type or task_type.lower() in {"unknown", "未知"}:
        if "巡查" in searchable or "巡检" in searchable or "公安" in department:
            task_type = "无人机巡查"
        elif "配送" in searchable or "物流" in department:
            task_type = "无人机配送"
    if task_type and not task_type.endswith("任务"):
        task_type += "任务"
    return task_type if department in task_type else f"{department}{task_type}"


def _requirement_changes(previous: list[JsonObject], current: list[JsonObject]) -> list[str]:
    changes: list[str] = []
    previous_by_department = {str(item.get("department") or ""): item for item in previous}
    current_by_department = {str(item.get("department") or ""): item for item in current}
    common_departments = sorted(set(previous_by_department) & set(current_by_department))
    pairs = [
        (previous_by_department[department], current_by_department[department])
        for department in common_departments
        if department
    ]
    if not pairs:
        pairs = list(zip(previous, current, strict=False))
    for before, after in pairs:
        department = str(after.get("department") or before.get("department") or "相关部门")
        before_clock = _clock_range(before)
        after_clock = _clock_range(after)
        if before_clock != after_clock and all(before_clock) and all(after_clock):
            changes.append(
                f"{department}时间 {_format_clock(before_clock)} → {_format_clock(after_clock)}"
            )
        before_alt = "、".join(_altitude_constraints(before))
        after_alt = "、".join(_altitude_constraints(after))
        if before_alt != after_alt:
            changes.append(f"{department}高度 {before_alt or '待确认'} → {after_alt or '待确认'}")
    return changes


def _altitude_constraints(requirement: JsonObject) -> list[str]:
    """Return only constraints that carry an altitude value.

    Normalized requirements may also retain reconstructed execution-time text
    in ``constraints``. History diffs must not present that text as an altitude
    value merely because both fields share the same container.
    """

    return [
        str(item)
        for item in (requirement.get("constraints") or [])
        if re.search(r"\d+(?:\.\d+)?\s*(?:米|m)(?:\s*(?:以下|以内|以上))?", str(item), re.I)
    ]


def _format_clock(value: tuple[time | None, time | None]) -> str:
    start, end = value
    return f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}" if start and end else "待确认"


def _comparison_text(value: DimensionComparison) -> str:
    time_text = f"时间重叠 {value.time_overlap_range}" if value.time_overlap else "时间无重叠"
    altitude_text = (
        f"高度重叠 {value.altitude_overlap_range}" if value.altitude_overlap else "高度无重叠"
    )
    if value.spatial_overlap is True:
        spatial_text = "空间仍重叠/共域"
    elif value.spatial_overlap is False:
        spatial_text = "空间无重叠"
    else:
        spatial_text = "空间待确认"
    status = "已形成" if value.composite_conflict else "未形成"
    composite = f"综合运行冲突 {status}（engine relation {value.composite_relation_count} 项）"
    return f"{time_text}；{altitude_text}；{spatial_text}；{composite}"
