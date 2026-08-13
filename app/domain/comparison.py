"""Pure comparison helpers for deterministic conflict rules.

Behavioral contract:

* ``None`` / unknown values are never treated as a conflict — comparison
  functions return ``False`` (or ``None`` for tri-state helpers) when the
  necessary information is missing;
* clock ranges may cross midnight: ``start_time > end_time`` means the window
  wraps to the next day;
* Chinese names receive only limited normalization (whitespace, full-width to
  half-width, a small suffix list) so results stay explainable.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import date, time

from app.schemas.requirement_analysis import (
    ResourceClaim,
    SpatialScope,
    TimeWindow,
)

_NAME_SUFFIXES: tuple[str, ...] = (
    "区域",
    "地区",
    "片区",
    "范围",
    "一带",
)

_MINUTES_PER_DAY = 24 * 60
_UNKNOWN_REGION_CODES = frozenset({"unknown", "未知", "待确认"})
_SAME_AREA_REFERENCES = ("同一", "相同", "上述区域", "该区域", "该作业区域")


def normalize_name(value: str) -> str:
    """Limited, explainable normalization for Chinese named areas/objects."""

    text = unicodedata.normalize("NFKC", value)
    text = "".join(text.split())
    text = text.lower()
    for suffix in _NAME_SUFFIXES:
        if len(text) > len(suffix) and text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    return text


def normalized_names_match(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return normalize_name(left) == normalize_name(right)


def date_ranges_overlap(
    left_start: date | None,
    left_end: date | None,
    right_start: date | None,
    right_end: date | None,
) -> bool | None:
    """Tri-state date overlap.

    Returns ``None`` when neither side has any date information (unknown),
    ``True``/``False`` otherwise. An open end is treated as unbounded.
    """

    left_known = left_start is not None or left_end is not None
    right_known = right_start is not None or right_end is not None
    if not left_known or not right_known:
        return None

    l_start = left_start or date.min
    l_end = left_end or date.max
    r_start = right_start or date.min
    r_end = right_end or date.max
    return l_start <= r_end and r_start <= l_end


def _clock_to_intervals(start: time, end: time) -> list[tuple[int, int]]:
    """Convert a clock range to minute intervals; wrap across midnight."""

    start_min = start.hour * 60 + start.minute
    end_min = end.hour * 60 + end.minute
    if start_min < end_min:
        return [(start_min, end_min)]
    if start_min == end_min:
        # Interpreted as a full-day window.
        return [(0, _MINUTES_PER_DAY)]
    return [(start_min, _MINUTES_PER_DAY), (0, end_min)]


def clock_ranges_overlap(
    left_start: time | None,
    left_end: time | None,
    right_start: time | None,
    right_end: time | None,
) -> bool | None:
    """Tri-state clock overlap with explicit cross-midnight handling."""

    if left_start is None or left_end is None or right_start is None or right_end is None:
        return None
    left_intervals = _clock_to_intervals(left_start, left_end)
    right_intervals = _clock_to_intervals(right_start, right_end)
    for l_lo, l_hi in left_intervals:
        for r_lo, r_hi in right_intervals:
            if l_lo < r_hi and r_lo < l_hi:
                return True
    return False


def time_windows_overlap(left: TimeWindow | None, right: TimeWindow | None) -> bool | None:
    """Tri-state overlap of two time windows.

    Rules:

    * missing windows → ``None`` (unknown, never treated as a conflict);
    * disjoint date ranges → ``False`` regardless of clock times;
    * disjoint explicit ``day_types`` → ``False``;
    * both clock ranges known → clock overlap decides;
    * otherwise fall back to the date-range result (``None`` if both open).
    """

    if left is None or right is None:
        return None

    date_result = date_ranges_overlap(
        left.start_date, left.end_date, right.start_date, right.end_date
    )
    if date_result is False:
        return False

    if left.day_types and right.day_types and not (left.day_types & right.day_types):
        return False

    clock_result = clock_ranges_overlap(
        left.start_time, left.end_time, right.start_time, right.end_time
    )
    if clock_result is not None:
        if clock_result is False:
            return False
        # Clocks overlap; dates are either overlapping or unknown here
        # (the disjoint case already returned above), so this is an overlap.
        return True

    return date_result


def spatial_scopes_overlap(left: SpatialScope | None, right: SpatialScope | None) -> bool | None:
    """Tri-state named-area overlap; unknown scopes never conflict."""

    if left is None or right is None:
        return None
    left_codes = set(left.region_codes) - _UNKNOWN_REGION_CODES
    right_codes = set(right.region_codes) - _UNKNOWN_REGION_CODES
    if left_codes & right_codes:
        return True

    left_names = {normalize_name(name) for name in left.named_areas}
    right_names = {normalize_name(name) for name in right.named_areas}
    if left_names & right_names:
        return True

    left_description = (left.description or "").strip()
    right_description = (right.description or "").strip()
    if left_description and right_description:
        if _same_area_reference(left_description) or _same_area_reference(right_description):
            return True
        left_normalized = normalize_name(left_description)
        right_normalized = normalize_name(right_description)
        if (
            left_normalized == right_normalized
            or left_normalized in right_normalized
            or right_normalized in left_normalized
        ):
            return True

    has_left_location = bool(left_codes or left_names or left_description)
    has_right_location = bool(right_codes or right_names or right_description)
    if not has_left_location or not has_right_location:
        return None
    return False


def altitude_interval(constraints: Iterable[str]) -> tuple[float, float] | None:
    """Extract a conservative altitude interval from explicit metre constraints."""

    intervals: list[tuple[float, float]] = []
    for constraint in constraints:
        text = unicodedata.normalize("NFKC", str(constraint))
        range_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:-|–|—|至|到|~)\s*"
            r"(\d+(?:\.\d+)?)\s*(?:米|m)",
            text,
            re.I,
        )
        if range_match:
            lower, upper = float(range_match.group(1)), float(range_match.group(2))
            intervals.append((min(lower, upper), max(lower, upper)))
            continue
        upper_match = re.search(
            r"(?:≤\s*)?(\d+(?:\.\d+)?)\s*(?:米|m)\s*(?:以下|以内)?",
            text,
            re.I,
        )
        if upper_match and ("以下" in text or "以内" in text or "≤" in text):
            intervals.append((0.0, float(upper_match.group(1))))
            continue
        lower_match = re.search(
            r"(?:≥\s*)?(\d+(?:\.\d+)?)\s*(?:米|m)\s*(?:以上)?",
            text,
            re.I,
        )
        if lower_match and ("以上" in text or "≥" in text):
            intervals.append((float(lower_match.group(1)), float("inf")))

    if not intervals:
        return None
    lower = max(item[0] for item in intervals)
    upper = min(item[1] for item in intervals)
    return (lower, upper) if lower <= upper else None


def altitude_intervals_overlap(
    left_constraints: Iterable[str], right_constraints: Iterable[str]
) -> bool | None:
    left = altitude_interval(left_constraints)
    right = altitude_interval(right_constraints)
    if left is None or right is None:
        return None
    return max(left[0], right[0]) <= min(left[1], right[1])


def _same_area_reference(description: str) -> bool:
    normalized = "".join(description.split())
    return any(marker in normalized for marker in _SAME_AREA_REFERENCES)


def required_area_in_excluded(
    required: SpatialScope | None, excluding: SpatialScope | None
) -> frozenset[str]:
    """Named areas required by one side that the other side excludes."""

    if required is None or excluding is None:
        return frozenset()
    if not required.named_areas or not excluding.excluded_areas:
        return frozenset()
    excluded_normalized = {normalize_name(name): name for name in excluding.excluded_areas}
    hits = {name for name in required.named_areas if normalize_name(name) in excluded_normalized}
    return frozenset(hits)


def resource_claims_match(left: ResourceClaim, right: ResourceClaim) -> bool:
    """Two claims target the same identifiable resource.

    Requires an explicit ``resource_id`` on both sides; matching only by
    ``resource_type`` would produce unexplainable false positives.
    """

    if left.resource_id is None or right.resource_id is None:
        return False
    if normalize_name(left.resource_type) != normalize_name(right.resource_type):
        return False
    return normalized_names_match(left.resource_id, right.resource_id)


def field_overlap_score(
    left: frozenset[str] | set[str],
    right: frozenset[str] | set[str],
) -> float:
    """Jaccard overlap of two normalized string sets; empty sets score 0.0."""

    left_normalized = {normalize_name(item) for item in left if item}
    right_normalized = {normalize_name(item) for item in right if item}
    if not left_normalized or not right_normalized:
        return 0.0
    intersection = len(left_normalized & right_normalized)
    union = len(left_normalized | right_normalized)
    if union == 0:
        return 0.0
    return intersection / union
