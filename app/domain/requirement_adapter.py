"""Deterministic adapter from ``RequirementDraft`` to ``NormalizedRequirement``.

The adapter never guesses. It only uses structured fields that already exist
on the interview draft, applies a finite normalization vocabulary, and records
every unmappable field in ``missing_fields`` so downstream rules can emit
explicit information-gap findings instead of silent false positives.

Fields that cannot be reliably extracted from the current draft model
(documented limitation, revisit when the draft model grows):

* ``spatial_scope.named_areas`` — ``area_description`` is free text; it is
  kept as ``description`` only;
* ``time_window`` — populated deterministically from
  ``timeliness_requirement`` when it carries a clear ``HH:MM-HH:MM`` range
  (see ``app.domain.parameter_parser``); otherwise unknown;
* ``resources`` — ``existing_resources`` lack resource ids and usage modes;
* ``prerequisites`` — no structured prerequisite field on the draft;
* ``exclusive_lead`` / ``claims_sole_approval`` — no structured flags;
* ``policy_constraints`` — evidence references are not typed constraints.
"""

from __future__ import annotations

import re

from app.domain.parameter_parser import parse_time_window
from app.schemas.domain import RequirementDraft
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    RequirementAction,
    SpatialScope,
)

# Finite action vocabulary. Order matters: the first matching action wins,
# and more restrictive intents take precedence over permissive ones.
_ACTION_KEYWORDS: tuple[tuple[RequirementAction, tuple[str, ...]], ...] = (
    (RequirementAction.PROHIBIT, ("禁止", "不得", "严禁")),
    (RequirementAction.RESTRICT, ("限制", "管控", "控制")),
    (RequirementAction.REQUIRE, ("必须", "应当", "需要")),
    (RequirementAction.BUILD, ("建设", "新建", "修建")),
    (
        RequirementAction.OPERATE,
        ("运营", "运行", "开展", "执行", "无人机巡查", "无人机配送", "巡查任务", "配送任务"),
    ),
    (RequirementAction.SHARE, ("共享", "交换", "开放数据")),
    (RequirementAction.ALLOW, ("允许", "开放", "支持")),
)

_FORMAL_OUTCOME_KEYWORDS: tuple[str, ...] = ("审批", "处置", "验收", "正式批复")

_CN_DIGITS = {
    "一": 1,
    "两": 2,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

_FREQUENCY_PATTERN = re.compile(r"^每(天|日|周|月|年)(\d+|[一两二三四五六七八九十])次$")

_FREQUENCY_UNIT_BY_PERIOD = {
    "天": "per_day",
    "日": "per_day",
    "周": "per_week",
    "月": "per_month",
    "年": "per_year",
}


def normalize_action(text: str) -> RequirementAction:
    """Map free text onto the finite action vocabulary; default unknown."""

    for action, keywords in _ACTION_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return action
    return RequirementAction.UNKNOWN


def parse_frequency(text: str) -> tuple[float, str] | None:
    """Parse a limited set of Chinese frequency expressions.

    Supported: ``每天N次`` / ``每日N次`` / ``每周N次`` / ``每月N次`` / ``每年N次``
    with Arabic digits or single Chinese numerals up to ten. Anything else
    returns ``None`` — the adapter must not guess.
    """

    stripped = "".join(text.split())
    match = _FREQUENCY_PATTERN.match(stripped)
    if match is None:
        return None
    period, count_text = match.groups()
    if count_text.isdigit():
        count = int(count_text)
    else:
        count = _CN_DIGITS[count_text]
    if count <= 0:
        return None
    return float(count), _FREQUENCY_UNIT_BY_PERIOD[period]


def normalize_requirement_draft(draft: RequirementDraft) -> NormalizedRequirement:
    """Convert one draft; deterministic and side-effect free."""

    missing: set[str] = set()

    department = draft.department_alias.value.strip()

    action_text = " ".join(
        [draft.title.value, *[objective.value for objective in draft.objectives]]
    )
    action = normalize_action(action_text)
    if action is RequirementAction.UNKNOWN and draft.business_problem is not None:
        # The interview extraction often places the operation verb in the
        # business problem (e.g. "开展无人机巡查") while the title stays a
        # plain noun phrase ("无人机巡查任务"). Supplement the action from the
        # business problem only when title+objectives were indeterminate, so a
        # known action is never overridden by less authoritative text.
        action = normalize_action(" ".join([draft.title.value, draft.business_problem.value]))
    if action is RequirementAction.UNKNOWN:
        missing.add("action")

    object_name: str | None = None
    if draft.task_objects:
        object_name = draft.task_objects[0].value.strip() or None
    if object_name is None:
        missing.add("object_name")

    jurisdiction = draft.jurisdiction_id.value.strip()
    spatial_scope = SpatialScope(
        region_codes=frozenset({jurisdiction}) if jurisdiction else frozenset(),
        named_areas=frozenset(),
        excluded_areas=frozenset(),
        description=(draft.area_description.value if draft.area_description else None),
    )
    # Named areas cannot be reliably split from free-text area descriptions.
    missing.add("spatial_scope.named_areas")

    operating_frequency: float | None = None
    frequency_unit: str | None = None
    if draft.frequency is not None:
        parsed = parse_frequency(draft.frequency.value)
        if parsed is not None:
            operating_frequency, frequency_unit = parsed
        else:
            missing.add("operating_frequency")
    else:
        missing.add("operating_frequency")

    # Deterministic time-window extraction: a clear ``HH:MM-HH:MM`` range in the
    # draft's timeliness text becomes the structured window; otherwise unknown.
    time_window = None
    if draft.timeliness_requirement is not None:
        time_window = parse_time_window(draft.timeliness_requirement.value)
    if time_window is None:
        missing.add("time_window")
    # Existing resources lack ids and usage modes; do not fabricate claims.
    if draft.existing_resources:
        missing.add("resources")
    missing.add("prerequisites")

    requires_formal_outcome = any(
        keyword in output.value
        for output in draft.expected_outputs
        for keyword in _FORMAL_OUTCOME_KEYWORDS
    )

    raw_text_parts = [draft.title.value, draft.business_problem.value]
    raw_text = "\n".join(part for part in raw_text_parts if part).strip() or draft.title.value

    return NormalizedRequirement(
        requirement_id=str(draft.id),
        source_requirement_id=str(draft.id),
        department=department,
        scenario_type=draft.scenario_type.value or None,
        action=action,
        object_type=None,
        object_name=object_name,
        spatial_scope=spatial_scope,
        time_window=time_window,
        operating_frequency=operating_frequency,
        frequency_unit=frequency_unit,
        responsible_departments=frozenset({department}) if department else frozenset(),
        exclusive_lead=False,
        claims_sole_approval=False,
        requires_formal_outcome=requires_formal_outcome,
        collaborating_departments=frozenset(
            stakeholder.value.strip()
            for stakeholder in draft.stakeholders
            if stakeholder.value.strip() and stakeholder.value.strip() != department
        ),
        resources=[],
        prerequisites=frozenset(),
        constraints=frozenset(
            constraint.value.strip() for constraint in draft.constraints if constraint.value.strip()
        ),
        policy_constraints=[],
        raw_text=raw_text[:8000],
        missing_fields=frozenset(missing),
    )


def normalize_requirement_drafts(
    drafts: list[RequirementDraft],
) -> list[NormalizedRequirement]:
    """Normalize a batch; output order is sorted by requirement id."""

    normalized = [normalize_requirement_draft(draft) for draft in drafts]
    return sorted(normalized, key=lambda item: item.requirement_id)
