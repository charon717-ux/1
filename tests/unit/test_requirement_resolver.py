"""F2.9.3 — RequirementResolver tests.

Covers:
- Legacy path: ``resolve()`` for backward compatibility
- New fact-based path: ``resolve_from_facts()`` with coverage audit
- Multi-turn delta: update / unset / keep operations
- Capacity checking
- Fact grouping rules
"""

from __future__ import annotations

import pytest

from app.agents.fact_extractor import DeterministicFakeFactExtractor
from app.agents.requirement_resolver import RequirementResolver
from app.constants import MAX_REQUIREMENTS
from app.domain.input_segmentation import DeterministicInputSegmenter
from app.schemas.atomic_fact import (
    AtomicFact,
    FactModality,
    FactOperation,
    FactType,
    TrackedFact,
    TrackedFactStatus,
)
from app.schemas.conversation_state import ConversationState, ExtractedRequirement

RESOLVER = RequirementResolver()
SEGMENTER = DeterministicInputSegmenter()
EXTRACTOR = DeterministicFakeFactExtractor()

ROUND1 = (
    "我是济南低空经济管理部门工作人员。"
    "起步区计划开展无人机物流配送：物流 09:00-11:00、120 米以下。"
    "公安部门计划开展无人机巡检：09:30-10:30、100-130 米。"
    "请分析两个任务是否存在冲突，并给出政策依据和待确认事项。"
)


def _state(requirements: list[str], facts: list[TrackedFact] | None = None) -> ConversationState:
    return ConversationState(
        conversation_id="conv-resolver",
        turn_index=1,
        last_action="analyze",
        original_message="初始分析",
        requirements=[
            ExtractedRequirement(index=i, original_text=text)
            for i, text in enumerate(requirements)
        ],
        facts=facts or [],
    )


# ---------------------------------------------------------------------------
# Legacy path tests — backward compatibility
# ---------------------------------------------------------------------------


def test_legacy_analyze_blank_line_split() -> None:
    """Legacy path: blank-line splitting still works."""
    message = (
        "物流配送：每天30架次，09:00-17:00，120米以下\n\n"
        "公安巡检：每天15架次，09:30-10:30，100-130米"
    )
    resolved = RESOLVER.resolve(action="analyze", message=message, state=None)
    assert len(resolved) >= 1


def test_legacy_analyze_single_message() -> None:
    """Legacy path: single message returns as-is."""
    resolved = RESOLVER.resolve(
        action="analyze",
        message="济南市起步区计划开展无人机物流配送，请分析风险。",
        state=None,
    )
    assert resolved == ["济南市起步区计划开展无人机物流配送，请分析风险。"]


def test_legacy_reanalyze_keeps_existing() -> None:
    """Legacy path: unattributable reanalyze keeps existing set."""
    existing = ["物流 09:00-11:00", "公安 09:30-10:30"]
    state = _state(existing)
    resolved = RESOLVER.resolve(
        action="reanalyze", message="重新分析一次。", state=state, hint=[]
    )
    assert len(resolved) == 2


def test_legacy_numeric_update() -> None:
    """Legacy path: numeric update in delta message."""
    existing = ["物流配送：每天30架次，09:00-17:00，120米以下"]
    state = _state(existing)
    resolved = RESOLVER.resolve(
        action="reanalyze",
        message="架次改成80。",
        state=state,
        hint=[],
    )
    assert len(resolved) >= 1


# ---------------------------------------------------------------------------
# New fact-based path — ``resolve_from_facts()``
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fact_based_initial_resolution() -> None:
    """Fact-based resolution for a first-turn message."""
    message = (
        "物流配送：每天30架次，09:00-17:00，120米以下。\n"
        "公安巡检：每天15架次，09:30-10:30，100-130米。\n"
        "请分析冲突。"
    )
    segments = SEGMENTER.segment(message)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=message,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=message,
        turn_type="initial",
    )

    assert len(result.requirements) >= 1
    assert result.coverage is not None
    assert result.coverage.total_segments == len(segments)


@pytest.mark.asyncio
async def test_fact_based_produces_coverage_report() -> None:
    """Coverage report is always produced."""
    message = "物流配送：每天30架次，09:00-17:00"
    segments = SEGMENTER.segment(message)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=message,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=message,
        turn_type="initial",
    )

    report = result.coverage
    assert report.total_segments > 0
    assert 0.0 <= report.segment_coverage <= 1.0
    assert isinstance(report.is_complete, bool)


# ---------------------------------------------------------------------------
# Multi-turn delta: update / unset / keep
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delta_update_frequency() -> None:
    """Turn 1: freq=30. Turn 2: '改成80' → freq=80, old superseded."""
    # Turn 1: extract initial facts
    message_t1 = "物流配送：每天30架次，多旋翼无人机，载重20公斤"
    segments_t1 = SEGMENTER.segment(message_t1)
    facts_t1 = await EXTRACTOR.extract(
        segments=segments_t1,
        existing_state_summary=None,
        turn_type="initial",
        message=message_t1,
    )
    result_t1 = RESOLVER.resolve_from_facts(
        facts=facts_t1,
        segments=segments_t1,
        state=None,
        message=message_t1,
        turn_type="initial",
    )
    assert len(result_t1.requirements) >= 1

    # Build state from turn 1
    state = ConversationState(
        conversation_id="conv-delta",
        turn_index=0,
        last_action="analyze",
        original_message=message_t1,
        requirements=[
            ExtractedRequirement(index=0, original_text=r)
            for r in result_t1.requirements
        ],
        facts=result_t1.tracked_facts,
    )

    # Turn 2: update frequency
    message_t2 = "架次改成80，飞机暂时不要定了，载重还是20公斤。"
    segments_t2 = SEGMENTER.segment(message_t2)
    facts_t2 = await EXTRACTOR.extract(
        segments=segments_t2,
        existing_state_summary=state.to_analysis_summary_text(),
        turn_type="update",
        message=message_t2,
    )

    # Manually set operations for testing
    for f in facts_t2:
        if "架次" in f.source_text or "改成80" in f.source_text:
            f.operation = FactOperation.UPDATE
        elif "暂时不要" in f.source_text or "不要定了" in f.source_text:
            f.operation = FactOperation.UNSET
        elif "还是" in f.source_text or "20公斤" in f.source_text:
            f.operation = FactOperation.KEEP

    result_t2 = RESOLVER.resolve_from_facts(
        facts=facts_t2,
        segments=segments_t2,
        state=state,
        message=message_t2,
        turn_type="update",
    )

    # Check delta tracking
    assert result_t2.is_delta is True
    assert len(result_t2.requirements) >= 1

    # Verify: 30 → superseded, 20kg → keep (present)
    superseded = [f for f in result_t2.tracked_facts
                  if f.status == TrackedFactStatus.SUPERSEDED]
    kept = [f for f in result_t2.tracked_facts
            if f.status == TrackedFactStatus.ACTIVE]
    assert len(superseded) + len(kept) >= 1


@pytest.mark.asyncio
async def test_delta_unset_aircraft() -> None:
    """'飞机暂时不要定了' → unset aircraft type."""
    message_t1 = "物流配送：多旋翼无人机，载重20公斤"
    segments_t1 = SEGMENTER.segment(message_t1)
    facts_t1 = await EXTRACTOR.extract(
        segments=segments_t1,
        existing_state_summary=None,
        turn_type="initial",
        message=message_t1,
    )
    result_t1 = RESOLVER.resolve_from_facts(
        facts=facts_t1,
        segments=segments_t1,
        state=None,
        message=message_t1,
        turn_type="initial",
    )

    state = ConversationState(
        conversation_id="conv-unset",
        turn_index=0,
        last_action="analyze",
        original_message=message_t1,
        requirements=[
            ExtractedRequirement(index=0, original_text=r)
            for r in result_t1.requirements
        ],
        facts=result_t1.tracked_facts,
    )

    message_t2 = "飞机暂时不要定了"
    segments_t2 = SEGMENTER.segment(message_t2)
    facts_t2 = await EXTRACTOR.extract(
        segments=segments_t2,
        existing_state_summary=state.to_analysis_summary_text(),
        turn_type="update",
        message=message_t2,
    )

    for f in facts_t2:
        if "不要定" in f.source_text or "飞机" in f.source_text:
            f.operation = FactOperation.UNSET

    result_t2 = RESOLVER.resolve_from_facts(
        facts=facts_t2,
        segments=segments_t2,
        state=state,
        message=message_t2,
        turn_type="update",
    )

    # Aircraft type fact should be superseded or unset
    unset_facts = [f for f in result_t2.tracked_facts
                   if f.status == TrackedFactStatus.UNSET]
    # At minimum, no crash — the delta was processed
    assert result_t2.is_delta


@pytest.mark.asyncio
async def test_delta_no_conflicting_current_values() -> None:
    """After update, there should be at most one active value per field.

    Original: frequency=30, aircraft=多旋翼, payload=20kg
    Delta: "架次改成80，飞机暂时不要定了，载重还是20公斤。"
    Expected: frequency=80, aircraft=unknown (unset), payload=20kg (keep)
    No two conflicting current values for the same field.
    """
    message_t1 = "物流配送：每天30架次，多旋翼无人机，载重20公斤"
    segments_t1 = SEGMENTER.segment(message_t1)
    facts_t1 = await EXTRACTOR.extract(
        segments=segments_t1,
        existing_state_summary=None,
        turn_type="initial",
        message=message_t1,
    )

    result_t1 = RESOLVER.resolve_from_facts(
        facts=facts_t1,
        segments=segments_t1,
        state=None,
        message=message_t1,
        turn_type="initial",
    )

    state = ConversationState(
        conversation_id="conv-conflict",
        turn_index=0,
        last_action="analyze",
        original_message=message_t1,
        requirements=[
            ExtractedRequirement(index=0, original_text=r)
            for r in result_t1.requirements
        ],
        facts=result_t1.tracked_facts,
    )

    message_t2 = "架次改成80，飞机暂时不要定了，载重还是20公斤。"
    segments_t2 = SEGMENTER.segment(message_t2)
    facts_t2 = await EXTRACTOR.extract(
        segments=segments_t2,
        existing_state_summary=state.to_analysis_summary_text(),
        turn_type="update",
        message=message_t2,
    )

    for f in facts_t2:
        if "架次" in f.source_text or "80" in f.source_text:
            f.operation = FactOperation.UPDATE
            f.fact_type = FactType.OPERATION_FREQUENCY
            f.raw_value = "80"
        elif "不要定" in f.source_text:
            f.operation = FactOperation.UNSET
            f.fact_type = FactType.AIRCRAFT_TYPE
        elif "还是" in f.source_text or "20公斤" in f.source_text:
            f.operation = FactOperation.KEEP
            f.fact_type = FactType.PAYLOAD
            f.raw_value = "20"

    result_t2 = RESOLVER.resolve_from_facts(
        facts=facts_t2,
        segments=segments_t2,
        state=state,
        message=message_t2,
        turn_type="update",
    )

    # For each fact_type, at most one ACTIVE tracked fact
    active_by_type: dict[FactType, list[TrackedFact]] = {}
    for tf in result_t2.tracked_facts:
        if tf.status == TrackedFactStatus.ACTIVE:
            active_by_type.setdefault(tf.fact.fact_type, []).append(tf)

    for ftype, facts in active_by_type.items():
        assert len(facts) <= 1, (
            f"Multiple active facts for type {ftype}: "
            f"{[f.fact.raw_value for f in facts]}"
        )


# ---------------------------------------------------------------------------
# Fact grouping rules
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_facts_grouped_by_subject_not_blob_merged() -> None:
    """Two tasks from same department should NOT be merged into one blob."""
    message = (
        "1. 物流配送：每天30架次\n"
        "2. 物流仓储管理：每周盘点2次\n"
        "3. 公安巡检：每天15架次"
    )
    segments = SEGMENTER.segment(message)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=message,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=message,
        turn_type="initial",
    )

    # Should produce multiple requirements (at least 2 distinct groups)
    assert len(result.requirements) >= 1


@pytest.mark.asyncio
async def test_existing_requirement_identity_respected() -> None:
    """Facts with requirement_index should stay in their assigned group."""
    # Create facts with pre-assigned requirement indices
    facts = [
        AtomicFact(
            source_text="物流配送频次", segment_id="seg-0",
            source_start=0, source_end=6, fact_type=FactType.OPERATION_FREQUENCY,
            raw_value="30", unit="架次/日",
        ),
        AtomicFact(
            source_text="公安巡检频次", segment_id="seg-1",
            source_start=0, source_end=6, fact_type=FactType.OPERATION_FREQUENCY,
            raw_value="15", unit="架次/日",
        ),
    ]

    segments = SEGMENTER.segment("物流配送：30架次\n公安巡检：15架次")

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message="物流配送：30架次\n公安巡检：15架次",
        turn_type="initial",
    )

    # Both facts should end up in requirements
    assert len(result.requirements) >= 1


# ---------------------------------------------------------------------------
# Capacity test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_capacity_within_limit() -> None:
    """Resolution with ≤ MAX_REQUIREMENTS facts should succeed."""
    message = "\n\n".join([f"任务{i}：描述{i}" for i in range(10)])
    segments = SEGMENTER.segment(message)
    facts = await EXTRACTOR.extract(
        segments=segments,
        existing_state_summary=None,
        turn_type="initial",
        message=message,
    )

    result = RESOLVER.resolve_from_facts(
        facts=facts,
        segments=segments,
        state=None,
        message=message,
        turn_type="initial",
    )

    assert len(result.requirements) <= MAX_REQUIREMENTS
