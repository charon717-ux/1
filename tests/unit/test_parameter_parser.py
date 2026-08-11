"""F2.9 — deterministic parameter parsing must be stable and LLM-independent."""

from __future__ import annotations

import pytest

from app.domain.parameter_parser import (
    canonical_time_window,
    parse_altitudes,
    parse_time_window,
    replace_altitude,
    replace_time_window,
)


# ---------------------------------------------------------------------------
# Time windows
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("09:00-11:00", "09:00-11:00"),
        ("物流每天9:00-11:00", "09:00-11:00"),
        ("下午14:00-15:00", "14:00-15:00"),
        ("下午2:00-3:00", "14:00-15:00"),
        ("上午9:00-11:00", "09:00-11:00"),
        ("9:00 至 11:00", "09:00-11:00"),
        ("9:00～11:00", "09:00-11:00"),
        ("公安巡检09:30-10:30", "09:30-10:30"),
    ],
)
def test_parse_time_window_handles_clear_formats(text: str, expected: str) -> None:
    assert canonical_time_window(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "物流配送",          # no clock range
        "每天执行",          # no time at all
        "2025-08-09",        # a date is not a clock range
        "120米以下",         # altitude is not a time window
        "12:00",             # single time, no range
    ],
)
def test_parse_time_window_unknown_stays_none(text: str) -> None:
    assert parse_time_window(text) is None
    assert canonical_time_window(text) is None


def test_parse_time_window_populates_clock_times() -> None:
    window = parse_time_window("物流 09:00-11:00、120 米以下")
    assert window is not None
    assert window.start_time is not None and window.start_time.hour == 9
    assert window.end_time is not None and window.end_time.hour == 11
    assert window.has_clock_range()


def test_replace_time_window_preserves_surrounding_text() -> None:
    assert (
        replace_time_window("公安巡检09:30-10:30高度100-130米", "14:00-15:00")
        == "公安巡检14:00-15:00高度100-130米"
    )


def test_replace_time_window_noop_when_no_clear_window() -> None:
    text = "公安巡检高度100-130米"
    assert replace_time_window(text, "14:00-15:00") == text


# ---------------------------------------------------------------------------
# Altitudes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("120米以下", ["120米以下"]),
        ("物流 120 米以下", ["120米以下"]),
        ("100-130米", ["100-130米"]),
        ("高度100-130 米", ["100-130米"]),
        ("100~130米", ["100-130米"]),
        ("100至130米", ["100-130米"]),
        ("80米以下、100-130米", ["100-130米", "80米以下"]),
    ],
)
def test_parse_altitudes_handles_clear_formats(text: str, expected: list[str]) -> None:
    assert parse_altitudes(text) == expected


@pytest.mark.parametrize("text", ["物流配送", "09:00-11:00", "城市上空", "120米上空"])
def test_parse_altitudes_unknown_stays_empty(text: str) -> None:
    assert parse_altitudes(text) == []


def test_replace_altitude_preserves_surrounding_text() -> None:
    assert (
        replace_altitude("物流高度120米以下、每天09:00-11:00", "80米以下")
        == "物流高度80米以下、每天09:00-11:00"
    )
    assert (
        replace_altitude("公安巡检09:30-10:30高度100-130米", "80米以下")
        == "公安巡检09:30-10:30高度80米以下"
    )


def test_replace_altitude_noop_when_no_clear_altitude() -> None:
    text = "公安巡检09:30-10:30"
    assert replace_altitude(text, "80米以下") == text
