"""F2.9.3d — State-Aware Operation Reconciliation tests.

Covers the two confirmed state-semantics defects plus the fail-fast contract:

Problem A — UPDATE on a missing field is silently dropped.
    The resolver now distinguishes a real UPDATE (has an ACTIVE match) from a
    FIRST ASSIGNMENT (unique requirement, fact_type absent) from genuine
    ambiguity (multiple candidates / no identity → unresolved).

Problem B — ACTIVE + UNSET was treated as a positive requirement.
    Effective-current-facts projection excludes UNSET tombstones from
    grouping / requirement text / pipeline while keeping them in state.

Regressions (spec §七):
  1. UPDATE existing fact 30 → 80
  2. UPDATE missing field + unique Requirement → first assignment
  3. UPDATE missing field + multiple Requirement candidates → unresolved
  4. UPDATE ambiguous same fact_type → unresolved
  5. UNSET fact stays persisted as tombstone
  6. UNSET fact not included in effective requirement text
  7. UNSET does not resurrect previous ADD value
  8. Next turn modifying another field, UNSET state continues
  9. DB round-trip after FIRST ASSIGNMENT still exists
  10. Real 4-turn stress flow

Plus §八 fail-fast: all business updates unresolved → flagged, never a
silent "successful" analysis.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.conversation_planner import ConversationDecision
from app.agents.requirement_resolver import (
    RequirementResolver,
    ResolutionResult,
)
from app.db.base import Base
from app.domain.input_segmentation import Segment, SegmentMarker
from app.repositories.conversation_state import ConversationStateRepository
from app.schemas.agent_chat import AgentChatTurnRequest, AgentChatTurnResponse
from app.schemas.atomic_fact import (
    AtomicFact,
    FactModality,
    FactOperation,
    FactType,
    TrackedFact,
    TrackedFactStatus,
)
from app.schemas.conversation_state import ConversationState, ExtractedRequirement
from app.schemas.pipeline import RequirementPipelineRequest, RequirementPipelineResponse
from app.schemas.web_search import WebSearchArgs, WebSearchOutput
from app.services.conversation_agent import ConversationAgentService
from app.services.conversation_state_store import ConversationStateStore
from app.tools.policy_evidence_tool import (
    PolicyEvidenceOutput,
    SearchPolicyEvidenceArgs,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_fact(
    fact_type: FactType,
    raw_value: str | None,
    unit: str | None = None,
    source_text: str = "",
    subject: str | None = None,
    actor: str | None = None,
    operation: FactOperation = FactOperation.ADD,
    modality: FactModality = FactModality.UNKNOWN,
    segment_id: str = "seg-0",
) -> AtomicFact:
    """Minimal AtomicFact factory for deterministic test isolation."""
    return AtomicFact(
        source_text=source_text or f"{fact_type.value}={raw_value}",
        segment_id=segment_id,
        source_start=0,
        source_end=len(source_text) if source_text else 10,
        fact_type=fact_type,
        raw_value=raw_value,
        unit=unit,
        subject=subject,
        actor=actor,
        modality=modality,
        operation=operation,
    )


def _make_segment(text: str, seg_id: str = "seg-0") -> Segment:
    return Segment(
        segment_id=seg_id,
        text=text,
        start_char=0,
        end_char=len(text),
        marker=SegmentMarker(kind="none", prefix=""),
    )


SEG = _make_segment("test")


def _state_from(
    resolution: ResolutionResult,
    message: str,
    turn_index: int = 0,
) -> ConversationState:
    """Build a ConversationState from a ResolutionResult (resolver-level tests)."""
    return ConversationState(
        conversation_id="conv-f2-9-3d",
        turn_index=turn_index,
        last_action="analyze" if turn_index == 0 else "reanalyze",
        original_message=message,
        requirements=[
            ExtractedRequirement(index=i, original_text=r)
            for i, r in enumerate(resolution.requirements)
        ],
        facts=list(resolution.tracked_facts),
    )


def _active_positive(tracked: list[TrackedFact], fact_type: FactType) -> list[TrackedFact]:
    """Effective positive facts of a type: ACTIVE and not an UNSET tombstone."""
    return [
        f for f in tracked
        if f.status == TrackedFactStatus.ACTIVE
        and f.fact.fact_type == fact_type
        and f.fact.operation != FactOperation.UNSET
    ]


def _mock_response(action: str = "analyze") -> AgentChatTurnResponse:
    return AgentChatTurnResponse(
        conversation_id="test",
        action=action,
        answer="test answer",
        pipeline=None,
    )


# ---------------------------------------------------------------------------
# Reg 1: UPDATE existing fact 30 → 80
# ---------------------------------------------------------------------------


def test_update_existing_fact_supersedes_old() -> None:
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None,
        message="t1", turn_type="initial",
    )
    state = _state_from(res1, "t1", turn_index=0)

    t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                   source_text="改成80架次", operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state,
        message="t2", turn_type="update",
    )

    assert not res2.unresolved_operations, f"Unresolved: {res2.unresolved_operations}"
    active_freq = _active_positive(res2.tracked_facts, FactType.OPERATION_FREQUENCY)
    assert len(active_freq) == 1, f"Expected 1 ACTIVE freq, got {len(active_freq)}"
    assert active_freq[0].fact.raw_value == "80"
    # Old value 30 is history (§五: SUPERSEDED → history only): it must NOT
    # render as an effective/positive constraint. F2.9.3c export keeps the
    # SUPERSEDED fact in state (marked with superseded_by) so the 协调修改记录
    # section can render before/after values — the active set still contains
    # exactly the new value and nothing else.
    superseded_30 = [
        f for f in res2.tracked_facts
        if f.fact.fact_type == FactType.OPERATION_FREQUENCY
        and f.status == TrackedFactStatus.SUPERSEDED
        and f.fact.raw_value == "30"
    ]
    assert len(superseded_30) == 1, (
        f"Old 30 must be preserved as SUPERSEDED history: "
        f"{[(f.fact.raw_value, f.status.value) for f in res2.tracked_facts]}"
    )
    assert superseded_30[0].superseded_by is not None
    assert not any(
        f.fact.fact_type == FactType.OPERATION_FREQUENCY
        and f.status == TrackedFactStatus.ACTIVE
        and f.fact.raw_value == "30"
        for f in res2.tracked_facts
    ), "Old 30 must never be active again"


# ---------------------------------------------------------------------------
# Reg 2: UPDATE missing field + unique Requirement → FIRST ASSIGNMENT
# ---------------------------------------------------------------------------


def test_update_missing_field_unique_requirement_first_assignment() -> None:
    """Single requirement, time_window absent → UPDATE becomes FIRST ASSIGNMENT."""
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None,
        message="t1", turn_type="initial",
    )
    state = _state_from(res1, "t1", turn_index=0)
    # Sanity: time_window is NOT present after turn 1.
    assert _active_positive(state.facts, FactType.TIME_WINDOW) == []

    t2 = [
        _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                   source_text="运行时间改到14点到20点",
                   operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state,
        message="运行时间改到14点到20点", turn_type="update",
    )

    assert not res2.unresolved_operations, (
        f"FIRST ASSIGNMENT must resolve, got {res2.unresolved_operations}"
    )
    tw = _active_positive(res2.tracked_facts, FactType.TIME_WINDOW)
    assert len(tw) == 1, f"Expected 1 ACTIVE time_window, got {len(tw)}"
    assert tw[0].fact.raw_value == "14:00-20:00"
    # Reclassified as a first assignment (ADD), not an orphan UPDATE.
    assert tw[0].fact.operation == FactOperation.ADD
    assert tw[0].requirement_index is not None
    assert any("14:00-20:00" in r for r in res2.requirements), (
        f"time_window must appear in requirements: {res2.requirements}"
    )


# ---------------------------------------------------------------------------
# Reg 3: UPDATE missing field + multiple Requirement candidates → unresolved
# ---------------------------------------------------------------------------


def test_update_missing_field_multiple_requirements_unresolved() -> None:
    """Two requirements, neither has time_window, no identity → unresolved."""
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送",
                   subject="物流配送", actor="物流部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次", subject="物流配送", actor="物流部门"),
        _make_fact(FactType.TASK_TYPE, "公安巡检", source_text="公安巡检",
                   subject="公安巡检", actor="公安部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "50", unit="架次/日",
                   source_text="每天50架次", subject="公安巡检", actor="公安部门"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None,
        message="t1", turn_type="initial",
    )
    assert len(res1.requirements) == 2, (
        f"Expected 2 distinct requirements, got {len(res1.requirements)}"
    )
    state = _state_from(res1, "t1", turn_index=0)

    t2 = [
        _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                   source_text="运行时间改到14点到20点",
                   operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state,
        message="运行时间改到14点到20点", turn_type="update",
    )

    assert len(res2.unresolved_operations) == 1, (
        f"Expected 1 unresolved, got {res2.unresolved_operations}"
    )
    assert res2.unresolved_operations[0]["operation"] == "update"
    # No time_window was fabricated into either requirement.
    assert _active_positive(res2.tracked_facts, FactType.TIME_WINDOW) == []
    # Both original requirements preserved.
    assert len(res2.requirements) == 2


# ---------------------------------------------------------------------------
# Reg 4: UPDATE ambiguous same fact_type → unresolved
# ---------------------------------------------------------------------------


def test_update_ambiguous_same_fact_type_unresolved() -> None:
    """Two requirements each with a frequency; no identity → unresolved."""
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送",
                   subject="物流配送", actor="物流部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次", subject="物流配送", actor="物流部门"),
        _make_fact(FactType.TASK_TYPE, "公安巡检", source_text="公安巡检",
                   subject="公安巡检", actor="公安部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "50", unit="架次/日",
                   source_text="每天50架次", subject="公安巡检", actor="公安部门"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None,
        message="t1", turn_type="initial",
    )
    state = _state_from(res1, "t1", turn_index=0)

    # No subject / actor / overlapping source text → ambiguity.
    t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "77", unit="架次/日",
                   source_text="改成77", operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state,
        message="改成77", turn_type="update",
    )

    assert len(res2.unresolved_operations) == 1, (
        f"Ambiguous UPDATE must be unresolved, got {res2.unresolved_operations}"
    )
    active_freq = _active_positive(res2.tracked_facts, FactType.OPERATION_FREQUENCY)
    assert len(active_freq) == 2, (
        f"Both original freqs preserved, got "
        f"{[(f.fact.raw_value, f.status.value) for f in active_freq]}"
    )
    assert {f.fact.raw_value for f in active_freq} == {"30", "50"}


# ---------------------------------------------------------------------------
# Reg 5: UNSET fact stays persisted as tombstone (DB round-trip)
# ---------------------------------------------------------------------------


async def test_unset_fact_persists_as_tombstone() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()

    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3d-5", turn_index=0, message="t1",
            response=_mock_response("analyze"), tracked_facts=res1.tracked_facts,
        )
        await s.commit()

    # Turn 2: UNSET aircraft.
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-f2-9-3d-5")
    t2 = [
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                   operation=FactOperation.UNSET),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state, message="t2", turn_type="update",
    )
    assert not res2.unresolved_operations
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3d-5", turn_index=1, message="t2",
            response=_mock_response("reanalyze"), tracked_facts=res2.tracked_facts,
        )
        await s.commit()

    # Reload: the UNSET tombstone must still be in ConversationState.facts.
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        final = await store.load("conv-f2-9-3d-5")
    await engine.dispose()

    assert final is not None
    ac = [f for f in final.facts if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    assert len(ac) == 1, f"Expected 1 aircraft tombstone, got {len(ac)}"
    assert ac[0].status == TrackedFactStatus.ACTIVE
    assert ac[0].fact.operation == FactOperation.UNSET


# ---------------------------------------------------------------------------
# Reg 6: UNSET fact not included in effective requirement text
# ---------------------------------------------------------------------------


def test_unset_fact_excluded_from_requirement_text() -> None:
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    assert any("多旋翼" in r for r in res1.requirements), (
        "Sanity: aircraft present before UNSET"
    )
    state = _state_from(res1, "t1", turn_index=0)

    t2 = [
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                   operation=FactOperation.UNSET),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state, message="t2", turn_type="update",
    )
    assert not res2.unresolved_operations
    full_text = " ".join(res2.requirements)
    assert "多旋翼" not in full_text, (
        f"UNSET tombstone must NOT render as a positive constraint: {full_text}"
    )


# ---------------------------------------------------------------------------
# Reg 7: UNSET does not resurrect previous ADD value
# ---------------------------------------------------------------------------


def test_unset_does_not_resurrect_previous_add_value() -> None:
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    state = _state_from(res1, "t1", turn_index=0)

    t2 = [
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                   operation=FactOperation.UNSET),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state, message="t2", turn_type="update",
    )
    state2 = _state_from(res2, "t2", turn_index=1)

    # Turn 3: unrelated change — the UNSET must survive, ADD must NOT come back.
    t3 = [
        _make_fact(FactType.PAYLOAD, "25", unit="kg", source_text="载重改成25公斤",
                   operation=FactOperation.UPDATE),
    ]
    res3 = resolver.resolve_from_facts(
        facts=t3, segments=[SEG], state=state2, message="t3", turn_type="update",
    )
    ac = [f for f in res3.tracked_facts if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    active_ac = [f for f in ac if f.status == TrackedFactStatus.ACTIVE]
    assert len(active_ac) == 1, (
        f"Exactly 1 aircraft tombstone expected, got "
        f"{[(f.fact.operation.value, f.status.value) for f in ac]}"
    )
    assert active_ac[0].fact.operation == FactOperation.UNSET
    add_active = [
        f for f in ac
        if f.fact.operation == FactOperation.ADD and f.status == TrackedFactStatus.ACTIVE
    ]
    assert add_active == [], "UNSET must not resurrect the previous ADD value"
    assert "多旋翼" not in " ".join(res3.requirements)


# ---------------------------------------------------------------------------
# Reg 8: next turn modifying another field, UNSET state continues (DB round-trip)
# ---------------------------------------------------------------------------


async def test_unset_continues_across_followup_turn() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()

    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3d-8", turn_index=0, message="t1",
            response=_mock_response("analyze"), tracked_facts=res1.tracked_facts,
        )
        await s.commit()

    async def next_state(
        state: ConversationState | None,
        facts: list[AtomicFact],
        msg: str,
        turn_idx: int,
    ) -> ConversationState | None:
        res = resolver.resolve_from_facts(
            facts=facts, segments=[SEG], state=state, message=msg, turn_type="update",
        )
        assert not res.unresolved_operations, f"Unresolved: {res.unresolved_operations}"
        async with session_factory() as s:
            store = ConversationStateStore(ConversationStateRepository(s))
            await store.save_from_turn(
                conversation_id="conv-f2-9-3d-8", turn_index=turn_idx, message=msg,
                response=_mock_response("reanalyze"), tracked_facts=res.tracked_facts,
            )
            await s.commit()
        async with session_factory() as s:
            store = ConversationStateStore(ConversationStateRepository(s))
            return await store.load("conv-f2-9-3d-8")

    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-f2-9-3d-8")

    # Turn 2: UNSET aircraft. Turn 3: modify freq — unrelated.
    state2 = await next_state(
        state,
        [_make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                    operation=FactOperation.UNSET)],
        "飞机不要定了", 1,
    )
    state3 = await next_state(
        state2,
        [_make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                    source_text="改成80架次", operation=FactOperation.UPDATE)],
        "改成80架次", 2,
    )
    await engine.dispose()

    assert state3 is not None
    ac = [f for f in state3.facts if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    assert len(ac) == 1
    assert ac[0].status == TrackedFactStatus.ACTIVE
    assert ac[0].fact.operation == FactOperation.UNSET
    assert not any(
        f.fact.fact_type == FactType.AIRCRAFT_TYPE
        and f.fact.operation == FactOperation.ADD
        and f.status == TrackedFactStatus.ACTIVE
        for f in state3.facts
    )
    freq = [f for f in state3.facts
            if f.fact.fact_type == FactType.OPERATION_FREQUENCY
            and f.status == TrackedFactStatus.ACTIVE]
    assert len(freq) == 1 and freq[0].fact.raw_value == "80"


# ---------------------------------------------------------------------------
# Reg 9: DB round-trip after FIRST ASSIGNMENT still exists
# ---------------------------------------------------------------------------


async def test_first_assignment_survives_db_roundtrip() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()

    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3d-9", turn_index=0, message="t1",
            response=_mock_response("analyze"), tracked_facts=res1.tracked_facts,
        )
        await s.commit()

    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-f2-9-3d-9")
    t2 = [
        _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                   source_text="运行时间改到14点到20点",
                   operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state, message="t2", turn_type="update",
    )
    assert not res2.unresolved_operations, f"Unresolved: {res2.unresolved_operations}"
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3d-9", turn_index=1, message="t2",
            response=_mock_response("reanalyze"), tracked_facts=res2.tracked_facts,
        )
        await s.commit()

    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        final = await store.load("conv-f2-9-3d-9")
    await engine.dispose()

    assert final is not None
    tw = [f for f in final.facts
          if f.fact.fact_type == FactType.TIME_WINDOW
          and f.status == TrackedFactStatus.ACTIVE]
    assert len(tw) == 1, f"FIRST ASSIGNMENT must survive round-trip, got {len(tw)}"
    assert tw[0].fact.raw_value == "14:00-20:00"
    assert tw[0].fact.operation == FactOperation.ADD


# ---------------------------------------------------------------------------
# Reg 10: real 4-turn stress flow (the confirmed defect scenario)
# ---------------------------------------------------------------------------


async def test_real_4_turn_stress_flow() -> None:
    """Turn1 freq/payload/aircraft (no time) → Turn2 freq→80 → Turn3 aircraft
    UNSET + payload KEEP → Turn4 '时间改到14:00-20:00' → FIRST ASSIGNMENT.

    Final: freq=80, time=14:00-20:00, payload=20, aircraft unknown — and NO
    '多旋翼' anywhere in the requirement text.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()

    turns: list[tuple[list[AtomicFact], str]] = [
        # Turn 1 — no time_window (the confirmed defect precondition).
        ([
            _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
            _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                       source_text="每天30架次"),
            _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
            _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
        ], "每天30架次，多旋翼无人机，载重20公斤"),
        # Turn 2 — UPDATE freq 30→80.
        ([
            _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                       source_text="改成80架次", operation=FactOperation.UPDATE),
        ], "架次改成80"),
        # Turn 3 — UNSET aircraft + KEEP payload.
        ([
            _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                       operation=FactOperation.UNSET),
            _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤",
                       operation=FactOperation.KEEP),
        ], "机型不要定了，载重还是20公斤"),
        # Turn 4 — time_window does not exist yet → FIRST ASSIGNMENT.
        ([
            _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                       source_text="运行时间改到14点到20点",
                       operation=FactOperation.UPDATE),
        ], "时间改到14点到20点"),
    ]

    state: ConversationState | None = None
    res4: ResolutionResult | None = None
    for turn_idx, (facts, msg) in enumerate(turns):
        res = resolver.resolve_from_facts(
            facts=facts, segments=[SEG], state=state,
            message=msg, turn_type="initial" if turn_idx == 0 else "update",
        )
        assert not res.unresolved_operations, (
            f"Turn {turn_idx + 1} must resolve. Unresolved: {res.unresolved_operations}"
        )
        async with session_factory() as s:
            store = ConversationStateStore(ConversationStateRepository(s))
            await store.save_from_turn(
                conversation_id="conv-f2-9-3d-10", turn_index=turn_idx, message=msg,
                response=_mock_response("analyze" if turn_idx == 0 else "reanalyze"),
                tracked_facts=res.tracked_facts,
            )
            await s.commit()
        async with session_factory() as s:
            store = ConversationStateStore(ConversationStateRepository(s))
            state = await store.load("conv-f2-9-3d-10")
        res4 = res

    await engine.dispose()

    assert state is not None
    assert res4 is not None
    assert not res4.all_operations_unresolved

    active = [f for f in state.facts if f.status == TrackedFactStatus.ACTIVE]
    freq = [f for f in active if f.fact.fact_type == FactType.OPERATION_FREQUENCY]
    assert len(freq) == 1 and freq[0].fact.raw_value == "80"
    time = [f for f in active if f.fact.fact_type == FactType.TIME_WINDOW]
    assert len(time) == 1 and time[0].fact.raw_value == "14:00-20:00"
    pay = [f for f in active if f.fact.fact_type == FactType.PAYLOAD]
    assert len(pay) == 1 and pay[0].fact.raw_value == "20"
    ac = [f for f in active if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    assert len(ac) == 1 and ac[0].fact.operation == FactOperation.UNSET, (
        f"aircraft must be an UNSET tombstone, got "
        f"{[(f.fact.operation.value, f.fact.raw_value) for f in ac]}"
    )

    # Pipeline-facing requirement text must reflect the effective state.
    req_text = " ".join(res4.requirements)
    assert "80" in req_text and "14:00-20:00" in req_text
    assert "多旋翼" not in req_text, (
        f"'当前采用多旋翼' must never appear after UNSET: {req_text}"
    )


# ---------------------------------------------------------------------------
# Fail-fast: all business updates unresolved → flagged, never a fake success
# ---------------------------------------------------------------------------


def test_resolver_flags_all_operations_unresolved() -> None:
    """Resolver-level: every incoming update unresolved → flag set."""
    resolver = RequirementResolver()
    t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送",
                   subject="物流配送", actor="物流部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次", subject="物流配送", actor="物流部门"),
        _make_fact(FactType.TASK_TYPE, "公安巡检", source_text="公安巡检",
                   subject="公安巡检", actor="公安部门"),
        _make_fact(FactType.OPERATION_FREQUENCY, "50", unit="架次/日",
                   source_text="每天50架次", subject="公安巡检", actor="公安部门"),
    ]
    res1 = resolver.resolve_from_facts(
        facts=t1, segments=[SEG], state=None, message="t1", turn_type="initial",
    )
    state = _state_from(res1, "t1", turn_index=0)

    t2 = [
        _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                   source_text="运行时间改到14点到20点",
                   operation=FactOperation.UPDATE),
    ]
    res2 = resolver.resolve_from_facts(
        facts=t2, segments=[SEG], state=state,
        message="运行时间改到14点到20点", turn_type="update",
    )
    assert len(res2.unresolved_operations) == 1
    assert res2.all_operations_unresolved is True, (
        "All updates unresolved must be explicitly flagged, not silently dropped"
    )


async def test_agent_clarifies_when_all_updates_unresolved() -> None:
    """Agent-level: when every business update is unresolved, the turn enters
    the clarification path — the pipeline must NOT run."""

    class StubExtractor:
        prompt_version = "stub-v1"

        async def extract(
            self,
            segments: list[Segment],
            existing_state_summary: str | None,
            turn_type: str,
            message: str,
        ) -> list[AtomicFact]:
            return [_make_fact(
                FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                source_text="运行时间改到14点到20点",
                operation=FactOperation.UPDATE,
            )]

    class StubPlanner:
        async def decide(self, request: AgentChatTurnRequest) -> ConversationDecision:
            return ConversationDecision(
                action="reanalyze", execution_summary="用户修改了条件，重新分析",
            )

        async def compose_answer(
            self,
            request: AgentChatTurnRequest,
            decision: ConversationDecision,
            tool_context: str,
        ) -> str:
            return "已基于 reanalyze 答复。"

    class StubPipeline:
        def __init__(self) -> None:
            self.calls: list[RequirementPipelineRequest] = []

        async def run(
            self, request: RequirementPipelineRequest
        ) -> RequirementPipelineResponse:
            self.calls.append(request)
            raise AssertionError("pipeline must not run on all-unresolved")

    class StubPolicySearch:
        async def search(
            self, args: SearchPolicyEvidenceArgs
        ) -> PolicyEvidenceOutput:
            return PolicyEvidenceOutput(
                query=args.query, status="none", evidence=[], policy_evidence=[]
            )

    class StubWebSearch:
        async def search(self, args: WebSearchArgs) -> WebSearchOutput:
            return WebSearchOutput(
                query=args.query, results=[], status="none"
            )

    pipeline = StubPipeline()
    service = ConversationAgentService(
        planner=StubPlanner(),
        pipeline_service=pipeline,
        policy_search=StubPolicySearch(),
        web_search=StubWebSearch(),
        allow_web_search=False,
        enable_semantic_analysis=False,
        state_store=None,
        fact_extractor=StubExtractor(),
    )

    result = await service.run_turn(
        AgentChatTurnRequest(
            conversation_id="conv-f2-9-3d-failfast",
            message="运行时间改到14点到20点",
        )
    )

    assert result.action == "clarify", f"Expected clarify, got {result.action}"
    assert result.pipeline is None
    assert pipeline.calls == [], "Pipeline must not run on an all-unresolved turn"
    assert "无法确认" in result.answer, (
        f"Answer must surface the unresolved operations: {result.answer}"
    )
    assert "time_window" in result.answer
