"""F2.9.3 — AtomicFact schema validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.atomic_fact import (
    AtomicFact,
    AtomicFactList,
    CoverageReport,
    FactModality,
    FactOperation,
    FactType,
    SegmentCoverage,
    SegmentDisposition,
    TrackedFact,
    TrackedFactStatus,
)


# ---------------------------------------------------------------------------
# AtomicFact validation
# ---------------------------------------------------------------------------


def test_valid_atomic_fact() -> None:
    fact = AtomicFact(
        source_text="每天飞六七十架次",
        segment_id="seg-0",
        source_start=10,
        source_end=20,
        fact_type=FactType.OPERATION_FREQUENCY,
        raw_value="60-70",
        unit="架次/日",
        actor="企业",
        subject="物流配送频次",
        modality=FactModality.PREFERRED,
        operation=FactOperation.ADD,
        confidence=0.85,
    )
    assert fact.fact_type == FactType.OPERATION_FREQUENCY
    assert fact.raw_value == "60-70"
    assert fact.segment_id == "seg-0"


def test_minimal_atomic_fact() -> None:
    """Minimal valid fact: only required fields."""
    fact = AtomicFact(
        source_text="物流配送",
        segment_id="seg-0",
        source_start=0,
        source_end=4,
        fact_type=FactType.TASK_TYPE,
    )
    assert fact.fact_type == FactType.TASK_TYPE
    assert fact.modality == FactModality.UNKNOWN
    assert fact.operation == FactOperation.ADD
    assert fact.raw_value is None
    assert fact.unit is None


def test_source_end_must_exceed_source_start() -> None:
    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=10,
            source_end=5,  # invalid: end < start
            fact_type=FactType.TASK_TYPE,
        )


def test_source_end_equal_to_source_start_is_invalid() -> None:
    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=5,
            source_end=5,  # invalid: equal
            fact_type=FactType.TASK_TYPE,
        )


def test_source_text_too_long() -> None:
    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="x" * 2001,
            segment_id="seg-0",
            source_start=0,
            source_end=2000,
            fact_type=FactType.TASK_TYPE,
        )


def test_confidence_out_of_range() -> None:
    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=0,
            source_end=1,
            fact_type=FactType.TASK_TYPE,
            confidence=1.5,  # invalid: > 1.0
        )

    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=0,
            source_end=1,
            fact_type=FactType.TASK_TYPE,
            confidence=-0.1,  # invalid: < 0.0
        )


def test_negative_source_start_is_invalid() -> None:
    with pytest.raises(ValidationError):
        AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=-1,
            source_end=4,
            fact_type=FactType.TASK_TYPE,
        )


# ---------------------------------------------------------------------------
# AtomicFactList validation
# ---------------------------------------------------------------------------


def test_empty_fact_list() -> None:
    facts = AtomicFactList(facts=[])
    assert facts.facts == []


def test_fact_list_with_multiple_facts() -> None:
    facts = AtomicFactList(
        facts=[
            AtomicFact(
                source_text="freq", segment_id="seg-0",
                source_start=0, source_end=4, fact_type=FactType.OPERATION_FREQUENCY,
            ),
            AtomicFact(
                source_text="payload", segment_id="seg-0",
                source_start=5, source_end=12, fact_type=FactType.PAYLOAD,
            ),
        ]
    )
    assert len(facts.facts) == 2


# ---------------------------------------------------------------------------
# FactType enum
# ---------------------------------------------------------------------------


def test_all_fact_types_are_valid() -> None:
    for ft in FactType:
        fact = AtomicFact(
            source_text="test",
            segment_id="seg-0",
            source_start=0,
            source_end=1,
            fact_type=ft,
        )
        assert fact.fact_type == ft


def test_unresolved_fact_type() -> None:
    """UNRESOLVED_FACT is a valid type for incomplete information."""
    fact = AtomicFact(
        source_text="航线最好不要太高",
        segment_id="seg-2",
        source_start=0,
        source_end=8,
        fact_type=FactType.UNRESOLVED_FACT,
        raw_value="不要太高",
        modality=FactModality.PREFERRED,
    )
    assert fact.fact_type == FactType.UNRESOLVED_FACT
    assert fact.raw_value == "不要太高"


# ---------------------------------------------------------------------------
# FactModality
# ---------------------------------------------------------------------------


def test_modality_values() -> None:
    for mod in FactModality:
        fact = AtomicFact(
            source_text="test", segment_id="seg-0",
            source_start=0, source_end=1,
            fact_type=FactType.TASK_TYPE,
            modality=mod,
        )
        assert fact.modality == mod


# ---------------------------------------------------------------------------
# FactOperation
# ---------------------------------------------------------------------------


def test_operation_values() -> None:
    for op in FactOperation:
        fact = AtomicFact(
            source_text="test", segment_id="seg-0",
            source_start=0, source_end=1,
            fact_type=FactType.TASK_TYPE,
            operation=op,
        )
        assert fact.operation == op


# ---------------------------------------------------------------------------
# SegmentCoverage
# ---------------------------------------------------------------------------


def test_segment_coverage_covered() -> None:
    sc = SegmentCoverage(
        segment_id="seg-0",
        segment_text_preview="物流配送 09:00-11:00",
        disposition=SegmentDisposition.COVERED_BY_FACT,
        referencing_fact_indices=[0, 1],
    )
    assert sc.disposition == SegmentDisposition.COVERED_BY_FACT
    assert sc.referencing_fact_indices == [0, 1]


def test_segment_coverage_unresolved() -> None:
    sc = SegmentCoverage(
        segment_id="seg-3",
        segment_text_preview="航线最好不要太高",
        disposition=SegmentDisposition.UNRESOLVED,
        reason="No fact references this segment",
    )
    assert sc.disposition == SegmentDisposition.UNRESOLVED
    assert sc.reason is not None


# ---------------------------------------------------------------------------
# CoverageReport
# ---------------------------------------------------------------------------


def test_coverage_report_complete() -> None:
    report = CoverageReport(
        total_segments=3,
        segments=[
            SegmentCoverage(
                segment_id="seg-0", segment_text_preview="A",
                disposition=SegmentDisposition.COVERED_BY_FACT,
                referencing_fact_indices=[0],
            ),
            SegmentCoverage(
                segment_id="seg-1", segment_text_preview="B",
                disposition=SegmentDisposition.COVERED_BY_FACT,
                referencing_fact_indices=[1],
            ),
            SegmentCoverage(
                segment_id="seg-2", segment_text_preview="请分析",
                disposition=SegmentDisposition.INSTRUCTION,
            ),
        ],
        segment_coverage=1.0,
        unaccounted_count=0,
        unaccounted_segments=[],
        fact_traceability={"0": [0], "1": [1]},
        is_complete=True,
    )
    assert report.is_complete
    assert report.unaccounted_count == 0


def test_coverage_report_incomplete() -> None:
    report = CoverageReport(
        total_segments=4,
        segments=[
            SegmentCoverage(
                segment_id="seg-0", segment_text_preview="A",
                disposition=SegmentDisposition.COVERED_BY_FACT,
                referencing_fact_indices=[0],
            ),
            SegmentCoverage(
                segment_id="seg-1", segment_text_preview="请分析冲突",
                disposition=SegmentDisposition.INSTRUCTION,
            ),
            SegmentCoverage(
                segment_id="seg-2", segment_text_preview="B",
                disposition=SegmentDisposition.UNRESOLVED,
                reason="No fact references",
            ),
            SegmentCoverage(
                segment_id="seg-3", segment_text_preview="C",
                disposition=SegmentDisposition.CONTEXT,
            ),
        ],
        segment_coverage=0.5,  # 1 covered / 2 non-instruction
        unaccounted_count=1,
        unaccounted_segments=[
            SegmentCoverage(
                segment_id="seg-2", segment_text_preview="B",
                disposition=SegmentDisposition.UNRESOLVED,
                reason="No fact references",
            ),
        ],
        fact_traceability={"0": [0]},
        is_complete=False,
    )
    assert not report.is_complete
    assert report.unaccounted_count == 1
    assert report.segment_coverage == 0.5


# ---------------------------------------------------------------------------
# TrackedFact
# ---------------------------------------------------------------------------


def test_tracked_fact_active() -> None:
    fact = AtomicFact(
        source_text="test", segment_id="seg-0",
        source_start=0, source_end=1, fact_type=FactType.TASK_TYPE,
    )
    tf = TrackedFact(
        id="abc123",
        fact=fact,
        status=TrackedFactStatus.ACTIVE,
        turn_added=0,
    )
    assert tf.status == TrackedFactStatus.ACTIVE
    assert tf.fact.fact_type == FactType.TASK_TYPE


def test_tracked_fact_superseded() -> None:
    fact = AtomicFact(
        source_text="test", segment_id="seg-0",
        source_start=0, source_end=1, fact_type=FactType.PAYLOAD,
    )
    tf = TrackedFact(
        id="abc123",
        fact=fact,
        status=TrackedFactStatus.SUPERSEDED,
        turn_added=0,
        superseded_by="def456",
    )
    assert tf.status == TrackedFactStatus.SUPERSEDED
    assert tf.superseded_by == "def456"
