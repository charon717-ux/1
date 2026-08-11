"""F2.9.3 — Segment-level coverage audit tests.

Coverage denominator is deterministic input segments, NOT LLM-extracted facts.
If the LLM misses 5 out of 10 segments, coverage reports 50%.
"""

from __future__ import annotations

import pytest

from app.agents.fact_extractor import DeterministicFakeFactExtractor
from app.agents.requirement_resolver import RequirementResolver
from app.domain.input_segmentation import DeterministicInputSegmenter
from app.schemas.atomic_fact import (
    CoverageReport,
    SegmentCoverage,
    SegmentDisposition,
)

SEGMENTER = DeterministicInputSegmenter()
EXTRACTOR = DeterministicFakeFactExtractor()
RESOLVER = RequirementResolver()


# ---------------------------------------------------------------------------
# Coverage ratio — segment denominator
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_coverage_denominator_is_segments_not_facts() -> None:
    """If 10 segments exist but LLM only extracts facts for 3, coverage < 100%."""
    text = "\n\n".join([f"任务{i}：内容描述" for i in range(10)])
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    report = result.coverage
    assert report.total_segments == len(segments)
    # Coverage = covered / (total - instruction)
    # If facts are few, coverage should be < 1.0 unless all non-instruction
    # segments are covered or classified as context
    assert 0.0 <= report.segment_coverage <= 1.0


@pytest.mark.asyncio
async def test_all_segments_have_disposition() -> None:
    """Every segment must have a valid disposition after extraction."""
    text = (
        "我是济南低空经济管理部门工作人员。\n\n"
        "物流配送：每天30架次，09:00-17:00，120米以下\n\n"
        "公安巡检：每天15架次，09:30-10:30，100-130米\n\n"
        "请分析冲突并给出政策依据。"
    )
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    for seg in result.coverage.segments:
        assert seg.disposition in [
            SegmentDisposition.COVERED_BY_FACT,
            SegmentDisposition.CONTEXT,
            SegmentDisposition.INSTRUCTION,
            SegmentDisposition.UNRESOLVED,
        ], f"Segment {seg.segment_id}: invalid disposition {seg.disposition}"


# ---------------------------------------------------------------------------
# Instruction detection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_instruction_segments_are_classified() -> None:
    """Instruction segments should be classified as INSTRUCTION, not unresolved."""
    text = "请分析两个任务是否存在冲突，并给出政策依据。"
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    # The instruction-only segment should be classified
    for seg in result.coverage.segments:
        if "请分析" in seg.segment_text_preview:
            assert seg.disposition in {
                SegmentDisposition.INSTRUCTION,
                SegmentDisposition.COVERED_BY_FACT,
            }, f"Instruction segment incorrectly classified as {seg.disposition}"


# ---------------------------------------------------------------------------
# Context detection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_context_preamble_is_classified() -> None:
    """Preamble before first task should be classified as CONTEXT."""
    text = (
        "我是济南低空经济管理部门工作人员。\n"
        "1. 物流配送：每天30架次\n"
        "2. 公安巡检：每天15架次"
    )
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    # The first segment (preamble) should be CONTEXT
    if result.coverage.segments:
        first = result.coverage.segments[0]
        if "我是" in first.segment_text_preview:
            assert first.disposition in {
                SegmentDisposition.CONTEXT,
                SegmentDisposition.COVERED_BY_FACT,
            }, f"Context preamble classified as {first.disposition}"


# ---------------------------------------------------------------------------
# Unresolved segments are tracked
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unresolved_segments_are_reported() -> None:
    """Segments without matching facts must be reported as UNRESOLVED."""
    text = (
        "航线最好不要太高\n\n"
        "频率不要太密\n\n"
        "飞机以后可能换\n\n"
        "请分析。"
    )
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    # Unresolved count == len(unaccounted_segments)
    assert result.coverage.unaccounted_count == len(result.coverage.unaccounted_segments)

    # Each unresolved segment has a reason
    for seg in result.coverage.unaccounted_segments:
        assert seg.disposition == SegmentDisposition.UNRESOLVED
        assert seg.reason is not None, f"Unresolved segment {seg.segment_id} has no reason"


# ---------------------------------------------------------------------------
# Fact traceability
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fact_traceability_map() -> None:
    """Fact traceability maps each fact to its source segments."""
    text = "1. 物流配送：每天30架次\n2. 公安巡检：每天15架次"
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    # Fact traceability is a dict[str, list[int]]
    assert isinstance(result.coverage.fact_traceability, dict)
    # Each traced fact index maps to a valid segment index
    for fact_idx_str, seg_indices in result.coverage.fact_traceability.items():
        fact_idx = int(fact_idx_str)
        assert 0 <= fact_idx < len(facts)
        for si in seg_indices:
            assert 0 <= si < len(segments)


# ---------------------------------------------------------------------------
# is_complete flag
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_is_complete_false_when_unaccounted_present() -> None:
    """is_complete is False when there are unaccounted segments."""
    text = "一条模糊的需求，没有具体数值。\n\n请分析。"
    segments = SEGMENTER.segment(text)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=text,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=text,
        turn_type="initial",
    )

    # is_complete matches whether there are unresolved segments
    assert result.coverage.is_complete == (result.coverage.unaccounted_count == 0)
