"""Deterministic extraction of clear-format low-altitude parameters (F2.9).

This module is the single place where unambiguous expressions are converted
into structured values without an LLM:

* ``HH:MM-HH:MM`` (optionally with a ``上午``/``下午`` prefix) -> ``TimeWindow``;
* ``N米以下`` and ``N-M米`` -> canonical altitude constraint strings.

Design rules:

* deterministic wins for clear formats — whether ``09:00-11:00`` becomes a
  structured time window must never depend on model randomness;
* unknown stays ``None`` — the fuzzy-semantics layer (LLM) only supplements;
* every function is pure and side-effect free, so tests run offline.
"""

from __future__ import annotations

import re
from datetime import time

from app.schemas.requirement_analysis import TimeWindow

#: Day-period prefixes that push a 12-hour-clock time into the afternoon.
_AFTERNOON_PREFIXES: frozenset[str] = frozenset({"下午", "傍晚", "晚间", "晚上"})

#: Accepted separators between the two clock times of a range.
_TIME_SEPARATORS = "[-~～—至到]"

_TIME_RANGE_PATTERN = re.compile(
    r"(?P<ampm>上午|中午|下午|傍晚|晚间|晚上)?\s*"
    r"(?P<h1>\d{1,2})\s*[:：]\s*(?P<m1>\d{1,2})\s*"
    rf"{_TIME_SEPARATORS}\s*"
    r"(?P<h2>\d{1,2})\s*[:：]\s*(?P<m2>\d{1,2})"
)

_ALT_BELOW_PATTERN = re.compile(r"(?P<alt>\d+(?:\.\d+)?)\s*米\s*以下")
_ALT_RANGE_PATTERN = re.compile(
    r"(?P<lo>\d+(?:\.\d+)?)\s*[-~～—至到]\s*(?P<hi>\d+(?:\.\d+)?)\s*米"
)


def _to_clock(hour: int, minute: int, ampm: str | None) -> time | None:
    """Convert to 24-hour clock; ``None`` when the value is not a valid time."""
    if ampm in _AFTERNOON_PREFIXES and 1 <= hour < 12:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def parse_time_window(text: str) -> TimeWindow | None:
    """Return the first ``HH:MM-HH:MM`` range in ``text`` as a ``TimeWindow``."""
    match = _TIME_RANGE_PATTERN.search(text)
    if match is None:
        return None
    start = _to_clock(int(match.group("h1")), int(match.group("m1")), match.group("ampm"))
    end = _to_clock(int(match.group("h2")), int(match.group("m2")), match.group("ampm"))
    if start is None or end is None:
        return None
    return TimeWindow(start_time=start, end_time=end)


def canonical_time_window(text: str) -> str | None:
    """Return the normalized ``HH:MM-HH:MM`` text of the first clear window."""
    parsed = parse_time_window(text)
    if parsed is None or parsed.start_time is None or parsed.end_time is None:
        return None
    return f"{parsed.start_time:%H:%M}-{parsed.end_time:%H:%M}"


def replace_time_window(text: str, replacement: str) -> str:
    """Replace the first clear ``HH:MM-HH:MM`` range with ``replacement``."""
    match = _TIME_RANGE_PATTERN.search(text)
    if match is None:
        return text
    return text[: match.start()] + replacement + text[match.end() :]


def _clean_number(raw: str) -> str:
    value = float(raw)
    if value.is_integer():
        return str(int(value))
    return str(value)


def parse_altitudes(text: str) -> list[str]:
    """Return canonical altitude constraints, e.g. ``["120米以下", "100-130米"]``."""
    found: list[str] = []
    for match in _ALT_RANGE_PATTERN.finditer(text):
        found.append(
            f"{_clean_number(match.group('lo'))}-{_clean_number(match.group('hi'))}米"
        )
    for match in _ALT_BELOW_PATTERN.finditer(text):
        found.append(f"{_clean_number(match.group('alt'))}米以下")
    return _dedup(found)


def replace_altitude(text: str, replacement: str) -> str:
    """Replace the first clear altitude expression with ``replacement``."""
    for pattern in (_ALT_RANGE_PATTERN, _ALT_BELOW_PATTERN):
        match = pattern.search(text)
        if match is not None:
            return text[: match.start()] + replacement + text[match.end() :]
    return text


def _dedup(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique
