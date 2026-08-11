"""F2.9.3 — Input Segmentation tests.

Covers all list formats, plain text, multi-paragraph, and edge cases.
"""

from __future__ import annotations

from app.domain.input_segmentation import DeterministicInputSegmenter

SEGMENTER = DeterministicInputSegmenter()


# ---------------------------------------------------------------------------
# Arabic numbered lists
# ---------------------------------------------------------------------------


def test_arabic_dot_numbered_list() -> None:
    segments = SEGMENTER.segment("1. 物流配送\n2. 公安巡检\n3. 城管巡查")
    assert len(segments) == 3
    assert segments[0].marker.kind == "arabic_dot"
    assert "物流配送" in segments[0].text
    assert "公安巡检" in segments[1].text
    assert "城管巡查" in segments[2].text


def test_arabic_comma_numbered_list() -> None:
    segments = SEGMENTER.segment("1、物流配送\n2、公安巡检")
    assert len(segments) == 2
    assert all(s.marker.kind == "arabic_comma" for s in segments)


def test_arabic_paren_numbered_list() -> None:
    segments = SEGMENTER.segment("1) 物流配送\n2) 公安巡检")
    assert len(segments) == 2
    assert all(s.marker.kind == "arabic_paren" for s in segments)


# ---------------------------------------------------------------------------
# Chinese numeral lists
# ---------------------------------------------------------------------------


def test_chinese_numeral_list() -> None:
    segments = SEGMENTER.segment("一、物流配送\n二、公安巡检\n三、城管巡查")
    assert len(segments) == 3
    assert all(s.marker.kind == "cn_numeral" for s in segments)


def test_chinese_paren_list() -> None:
    segments = SEGMENTER.segment("（一）物流配送\n（二）公安巡检")
    assert len(segments) == 2
    assert all(s.marker.kind == "cn_paren" for s in segments)


# ---------------------------------------------------------------------------
# Bullet lists
# ---------------------------------------------------------------------------


def test_dash_bullet_list() -> None:
    segments = SEGMENTER.segment("- 物流配送\n- 公安巡检\n- 城管巡查")
    assert len(segments) == 3
    assert all(s.marker.kind == "bullet_dash" for s in segments)


def test_star_bullet_list() -> None:
    segments = SEGMENTER.segment("* 物流配送\n* 公安巡检")
    assert len(segments) == 2
    assert all(s.marker.kind == "bullet_star" for s in segments)


# ---------------------------------------------------------------------------
# Blank line separation
# ---------------------------------------------------------------------------


def test_blank_line_separation() -> None:
    segments = SEGMENTER.segment(
        "我是济南低空经济管理部门。\n\n"
        "起步区计划开展无人机物流配送。\n\n"
        "请分析可行性。"
    )
    assert len(segments) == 3
    assert all(s.marker.kind == "blank_line" for s in segments)


def test_blank_line_single_paragraph_is_single_segment() -> None:
    segments = SEGMENTER.segment(
        "我是济南低空经济管理部门。起步区计划开展无人机物流配送。"
    )
    assert len(segments) == 1
    assert segments[0].marker.kind == "none"


# ---------------------------------------------------------------------------
# Plain natural language
# ---------------------------------------------------------------------------


def test_plain_natural_language_returns_single_segment() -> None:
    text = (
        "我们现在准备在济南做一个无人机物流试点，"
        "企业希望一天飞六七十架次，"
        "最好上午九点到下午五点都能运行。"
    )
    segments = SEGMENTER.segment(text)
    assert len(segments) == 1
    assert segments[0].marker.kind == "none"
    assert segments[0].text == text


def test_single_line_returns_single_segment() -> None:
    segments = SEGMENTER.segment("济南起步区物流配送 09:00-11:00 120米以下")
    assert len(segments) == 1


# ---------------------------------------------------------------------------
# Empty / whitespace
# ---------------------------------------------------------------------------


def test_empty_string_returns_empty() -> None:
    assert SEGMENTER.segment("") == []


def test_whitespace_only_returns_empty() -> None:
    assert SEGMENTER.segment("   \n  \n  ") == []


# ---------------------------------------------------------------------------
# Real-world Jinan text
# ---------------------------------------------------------------------------


def test_jinan_natural_text_single_segment() -> None:
    text = (
        "我们现在准备在济南做一个无人机物流试点，"
        "企业希望一天飞六七十架次，"
        "最好上午九点到下午五点都能运行。"
        "公安部门比较担心航线经过人口密集区域，"
        "应急部门希望发生突发事件时物流任务立即让位。"
        "飞机目前还没有最终确定，"
        "暂时考虑使用二十公斤级多旋翼无人机。"
        "另外生态敏感区域附近希望适当降低飞行频率。"
    )
    segments = SEGMENTER.segment(text)
    # Natural language paragraph → single segment
    assert len(segments) == 1
    assert segments[0].marker.kind == "none"
    assert segments[0].segment_id == "seg-0"


# ---------------------------------------------------------------------------
# Numbered items with context preamble
# ---------------------------------------------------------------------------


def test_numbered_with_context_preamble() -> None:
    text = (
        "我是济南低空经济管理部门工作人员。\n"
        "1. 起步区计划开展无人机物流配送：09:00-11:00、120米以下。\n"
        "2. 公安部门计划开展无人机巡检：09:30-10:30、100-130米。\n"
        "请分析两个任务是否存在冲突。"
    )
    segments = SEGMENTER.segment(text)
    assert len(segments) == 3
    # First segment is preamble (before first numbered marker)
    assert "我是济南低空经济管理部门工作人员" in segments[0].text
    assert segments[1].marker.kind == "arabic_dot"
    assert segments[2].marker.kind == "arabic_dot"


# ---------------------------------------------------------------------------
# 20-item capacity test
# ---------------------------------------------------------------------------


def test_twenty_items() -> None:
    lines = [f"{i}. 任务{i}描述内容" for i in range(1, 21)]
    text = "\n".join(lines)
    segments = SEGMENTER.segment(text)
    assert len(segments) == 20


# ---------------------------------------------------------------------------
# Source span tracking
# ---------------------------------------------------------------------------


def test_segment_source_spans() -> None:
    text = "1. 物流配送\n2. 公安巡检"
    segments = SEGMENTER.segment(text)
    assert len(segments) == 2
    # Verify start/end are within text bounds
    for seg in segments:
        assert seg.start_char >= 0
        assert seg.end_char <= len(text) + 1  # +1 for trailing \n
        assert seg.end_char > seg.start_char


def test_segment_ids_are_stable() -> None:
    segments = SEGMENTER.segment("1. A\n2. B\n3. C")
    assert [s.segment_id for s in segments] == ["seg-0", "seg-1", "seg-2"]


# ---------------------------------------------------------------------------
# Mixed content: numbers embedded in text are NOT list markers
# ---------------------------------------------------------------------------


def test_numbers_in_text_are_not_list_markers() -> None:
    text = "物流配送每天30架次。公安巡检计划每天15架次。请分析冲突。"
    segments = SEGMENTER.segment(text)
    assert len(segments) == 1  # single segment, not split by numbers in prose
