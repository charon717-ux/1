"""F2.9.3c — Fact persistence integration tests.

Verifies that tracked facts survive a real DB round-trip:
  Turn 1 → save → SQLite → reload → Turn 2 UPDATE → match → full state.

These are the tests that Case 4 (unit test, in-memory state) missed.

AtomicFacts are constructed manually to isolate the persistence layer from
the extractor's regex limitations. The real LLM extractor correctly produces
UPDATE/UNSET/KEEP operations; we model those here.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.requirement_resolver import RequirementResolver
from app.db.base import Base
from app.domain.input_segmentation import (
    DeterministicInputSegmenter,
    Segment,
    SegmentMarker,
)
from app.repositories.conversation_state import ConversationStateRepository
from app.schemas.agent_chat import AgentChatTurnResponse
from app.schemas.atomic_fact import (
    AtomicFact,
    FactModality,
    FactOperation,
    FactType,
    TrackedFactStatus,
)
from app.services.conversation_state_store import ConversationStateStore

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_mock_response(action: str = "analyze") -> AgentChatTurnResponse:
    return AgentChatTurnResponse(
        conversation_id="test",
        action=action,
        answer="test answer",
        pipeline=None,
    )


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
    """Minimal AtomicFact factory for test isolation."""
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


# ---------------------------------------------------------------------------
# Test 1: analyze saves tracked_facts → DB reload preserves them
# ---------------------------------------------------------------------------


async def test_analyze_saves_tracked_facts_to_db() -> None:
    """Turn 1 analyze: facts must survive save → reload round-trip."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    segmenter = DeterministicInputSegmenter()
    resolver = RequirementResolver()

    msg_t1 = "物流配送：每天30架次，多旋翼无人机，载重20公斤"
    segments = segmenter.segment(msg_t1)
    facts = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    resolution = resolver.resolve_from_facts(
        facts=facts, segments=segments, state=None,
        message=msg_t1, turn_type="initial",
    )

    # Save via store (production path)
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-1",
            turn_index=0, message=msg_t1,
            response=_build_mock_response("analyze"),
            tracked_facts=resolution.tracked_facts,
        )
        await session.commit()

    # Reload from a fresh session
    async with session_factory() as session:
        store2 = ConversationStateStore(ConversationStateRepository(session))
        restored = await store2.load("conv-f2-9-3c-1")

    await engine.dispose()

    assert restored is not None, "State should survive save → reload"
    assert len(restored.facts) >= 4, (
        f"Expected ≥4 facts (task, freq, aircraft, payload), got {len(restored.facts)}"
    )

    freq_facts = [f for f in restored.facts
                  if f.fact.fact_type == FactType.OPERATION_FREQUENCY]
    assert len(freq_facts) == 1, "Exactly one frequency fact"
    freq = freq_facts[0]
    assert freq.status == TrackedFactStatus.ACTIVE
    assert freq.fact.raw_value == "30"
    assert freq.requirement_index is not None

    ac = [f for f in restored.facts if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    assert len(ac) == 1 and ac[0].fact.raw_value == "多旋翼"

    pay = [f for f in restored.facts if f.fact.fact_type == FactType.PAYLOAD]
    assert len(pay) == 1 and pay[0].fact.raw_value == "20"

    assert restored.facts, "Facts must NOT be empty after save → reload"


# ---------------------------------------------------------------------------
# Test 2: Turn 2 UPDATE matches fact after DB reload
# ---------------------------------------------------------------------------


async def test_reanalyze_update_matches_fact_after_db_reload() -> None:
    """Turn 2: UPDATE frequency=80 must match Turn 1's freq=30 after DB reload."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    # --- Turn 1: initial analysis ---
    msg_t1 = "物流配送：每天30架次，多旋翼无人机，载重20公斤"
    facts_t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message=msg_t1, turn_type="initial",
    )

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-2",
            turn_index=0, message=msg_t1,
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await session.commit()

    # --- Turn 2: reload + reanalyze with UPDATE ---
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("conv-f2-9-3c-2")

    assert state is not None
    assert len(state.facts) >= 4, (
        f"Turn 1 facts should persist. Got {len(state.facts)} facts"
    )

    msg_t2 = "把每天的架次改成80，其他先不动。"
    facts_t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                   source_text="每天改成80架次",
                   operation=FactOperation.UPDATE),
    ]

    res_t2 = resolver.resolve_from_facts(
        facts=facts_t2, segments=[seg],
        state=state, message=msg_t2, turn_type="update",
    )

    await engine.dispose()

    # --- Assertions ---
    assert not res_t2.unresolved_operations, (
        f"UPDATE should match loaded facts. Unresolved: {res_t2.unresolved_operations}"
    )
    assert len(res_t2.requirements) >= 1

    # Resolver only preserves ACTIVE facts in tracked list.
    # SUPERSEDED facts are dropped — verify by checking ACTIVE set.
    all_freq = [f for f in res_t2.tracked_facts
                if f.fact.fact_type == FactType.OPERATION_FREQUENCY]
    # Only one freq fact should be ACTIVE (the new 80).
    active_freq = [f for f in all_freq if f.status == TrackedFactStatus.ACTIVE]
    assert len(active_freq) == 1, (
        f"Exactly 1 ACTIVE freq fact expected, got {len(active_freq)}: "
        f"{[(f.fact.raw_value, f.status.value) for f in all_freq]}"
    )
    assert active_freq[0].fact.raw_value == "80", (
        f"ACTIVE freq should be 80, got {active_freq[0].fact.raw_value}"
    )
    # 30 must NOT appear as ACTIVE
    freq_30_active = [f for f in active_freq if f.fact.raw_value == "30"]
    assert len(freq_30_active) == 0, "freq=30 must NOT be ACTIVE"

    # Unchanged facts still ACTIVE
    ac_active = [f for f in res_t2.tracked_facts
                 if f.status == TrackedFactStatus.ACTIVE
                 and f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    assert len(ac_active) == 1, "Aircraft type should still be ACTIVE"

    pay_active = [f for f in res_t2.tracked_facts
                  if f.status == TrackedFactStatus.ACTIVE
                  and f.fact.fact_type == FactType.PAYLOAD]
    assert len(pay_active) == 1, "Payload should still be ACTIVE"

    # Requirements text must contain 80, not 30
    full_text = " ".join(res_t2.requirements)
    assert "80" in full_text, f"Requirements should contain 80: {full_text}"
    assert "30" not in full_text, (
        f"Requirements should NOT contain old value 30: {full_text}"
    )


# ---------------------------------------------------------------------------
# Test 3: UNSET after reload removes fact correctly
# ---------------------------------------------------------------------------


async def test_reanalyze_unset_after_db_reload() -> None:
    """Turn 3: '飞机暂时不要定了' → aircraft_type UNSET, other facts preserved."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    # Turn 1
    msg_t1 = "物流配送：每天30架次，多旋翼无人机，载重20公斤"
    facts_t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message=msg_t1, turn_type="initial",
    )

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-3",
            turn_index=0, message=msg_t1,
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await session.commit()

    # Turn 2: UPDATE freq 30→80
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("conv-f2-9-3c-3")
    msg_t2 = "把每天的架次改成80"
    facts_t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                   source_text="每天改成80架次",
                   operation=FactOperation.UPDATE),
    ]
    res_t2 = resolver.resolve_from_facts(
        facts=facts_t2, segments=[seg], state=state,
        message=msg_t2, turn_type="update",
    )
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-3",
            turn_index=1, message=msg_t2,
            response=_build_mock_response("reanalyze"),
            tracked_facts=res_t2.tracked_facts,
        )
        await session.commit()

    # Turn 3: UNSET aircraft + KEEP payload
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("conv-f2-9-3c-3")
    assert state is not None
    assert len(state.facts) >= 4

    msg_t3 = "飞机暂时不要定了，载重还是20公斤。"
    facts_t3 = [
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                   operation=FactOperation.UNSET),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤",
                   operation=FactOperation.KEEP),
    ]
    res_t3 = resolver.resolve_from_facts(
        facts=facts_t3, segments=[seg], state=state,
        message=msg_t3, turn_type="update",
    )

    await engine.dispose()

    # Aircraft → UNSET (resolver creates ACTIVE TrackedFact wrapping UNSET AtomicFact)
    ac_all = [f for f in res_t3.tracked_facts
              if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    ac_active = [f for f in ac_all if f.status == TrackedFactStatus.ACTIVE]
    # After UNSET of the only aircraft fact, there should be 1 ACTIVE fact
    # with operation=UNSET (the old one with operation=ADD is dropped).
    assert len(ac_active) == 1, (
        f"Expected 1 ACTIVE aircraft fact (the UNSET one), got {len(ac_active)}"
    )
    assert ac_active[0].fact.operation == FactOperation.UNSET, (
        f"Aircraft fact should have operation=UNSET, got {ac_active[0].fact.operation}"
    )

    # Payload → ACTIVE (KEEP matches existing)
    payload_active = [f for f in res_t3.tracked_facts
                      if f.status == TrackedFactStatus.ACTIVE
                      and f.fact.fact_type == FactType.PAYLOAD]
    assert len(payload_active) == 1, "Payload should still be ACTIVE"

    # Frequency → still 80
    freq_active = [f for f in res_t3.tracked_facts
                   if f.status == TrackedFactStatus.ACTIVE
                   and f.fact.fact_type == FactType.OPERATION_FREQUENCY]
    assert len(freq_active) == 1
    assert freq_active[0].fact.raw_value == "80"

    assert len(res_t3.requirements) >= 1
    assert not res_t3.unresolved_operations, (
        f"Unresolved: {res_t3.unresolved_operations}"
    )


# ---------------------------------------------------------------------------
# Test 4: Non-pipeline turn (answer) does NOT wipe facts
# ---------------------------------------------------------------------------


async def test_answer_turn_preserves_facts() -> None:
    """answer turns must preserve existing facts, not overwrite with []."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    facts_t1 = [_make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日")]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message="每天30架次", turn_type="initial",
    )

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-np",
            turn_index=0, message="每天30架次",
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await session.commit()

    # Turn 2: answer (no pipeline, tracked_facts=None)
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-np",
            turn_index=1, message="谢谢",
            response=_build_mock_response("answer"),
            tracked_facts=None,
        )
        await session.commit()

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("conv-f2-9-3c-np")

    await engine.dispose()

    assert state is not None
    assert len(state.facts) >= 1, (
        f"Facts should survive answer turn. Got {len(state.facts)}"
    )


# ---------------------------------------------------------------------------
# Test 5: search_policy turn does NOT wipe facts
# ---------------------------------------------------------------------------


async def test_search_policy_turn_preserves_facts() -> None:
    """search_policy turns must preserve existing facts."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    facts_t1 = [_make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日")]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message="每天30架次", turn_type="initial",
    )

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-sp",
            turn_index=0, message="每天30架次",
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await session.commit()

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        await store.save_from_turn(
            conversation_id="conv-f2-9-3c-sp",
            turn_index=1, message="有政策依据吗？",
            response=_build_mock_response("search_policy"),
            tracked_facts=None,
        )
        await session.commit()

    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("conv-f2-9-3c-sp")

    await engine.dispose()

    assert state is not None
    assert len(state.facts) >= 1, (
        f"Facts should survive search_policy turn. Got {len(state.facts)}"
    )


# ---------------------------------------------------------------------------
# Test 6: Fresh state load for first turn returns None
# ---------------------------------------------------------------------------


async def test_load_never_seen_conversation_returns_none() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        store = ConversationStateStore(ConversationStateRepository(session))
        state = await store.load("nonexistent-conv")

    await engine.dispose()
    assert state is None


# ---------------------------------------------------------------------------
# Test 7: New store instance can continue same conversation
# ---------------------------------------------------------------------------


async def test_new_store_instance_continues_conversation() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    facts_t1 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日"),
    ]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message="每天30架次", turn_type="initial",
    )

    # Store instance 1 saves
    async with session_factory() as s1:
        store1 = ConversationStateStore(ConversationStateRepository(s1))
        await store1.save_from_turn(
            conversation_id="conv-f2-9-3c-new",
            turn_index=0, message="每天30架次",
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await s1.commit()

    # Store instance 2 loads (simulating a new HTTP request)
    async with session_factory() as s2:
        store2 = ConversationStateStore(ConversationStateRepository(s2))
        state = await store2.load("conv-f2-9-3c-new")
    assert state is not None, "State should survive new store instance"

    # Store instance 3 continues with UPDATE
    facts_t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                   operation=FactOperation.UPDATE),
    ]
    res_t2 = resolver.resolve_from_facts(
        facts=facts_t2, segments=[seg], state=state,
        message="改成80架次", turn_type="update",
    )

    async with session_factory() as s3:
        store3 = ConversationStateStore(ConversationStateRepository(s3))
        await store3.save_from_turn(
            conversation_id="conv-f2-9-3c-new",
            turn_index=1, message="改成80架次",
            response=_build_mock_response("reanalyze"),
            tracked_facts=res_t2.tracked_facts,
        )
        await s3.commit()

    async with session_factory() as s4:
        store4 = ConversationStateStore(ConversationStateRepository(s4))
        final = await store4.load("conv-f2-9-3c-new")

    await engine.dispose()

    assert final is not None
    assert len(final.facts) >= 1
    active_freq = [f for f in final.facts
                   if f.status == TrackedFactStatus.ACTIVE
                   and f.fact.fact_type == FactType.OPERATION_FREQUENCY]
    assert len(active_freq) == 1
    assert active_freq[0].fact.raw_value == "80"


# ---------------------------------------------------------------------------
# Test 8: Full 4-turn pressure test
# ---------------------------------------------------------------------------


async def test_full_4_turn_pressure_test() -> None:
    """Original pressure test scenario: 4 turns, full state tracking."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    resolver = RequirementResolver()
    seg = _make_segment("test")

    # Turn 1: initial
    facts_t1 = [
        _make_fact(FactType.TASK_TYPE, "物流配送", source_text="物流配送"),
        _make_fact(FactType.OPERATION_FREQUENCY, "30", unit="架次/日",
                   source_text="每天30架次"),
        _make_fact(FactType.TIME_WINDOW, "09:00-17:00", unit="时间",
                   source_text="运行时间09:00-17:00"),
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="多旋翼无人机"),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤"),
    ]
    res_t1 = resolver.resolve_from_facts(
        facts=facts_t1, segments=[seg], state=None,
        message="t1", turn_type="initial",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-pressure",
            turn_index=0, message="t1",
            response=_build_mock_response("analyze"),
            tracked_facts=res_t1.tracked_facts,
        )
        await s.commit()

    # Turn 2: UPDATE freq 30→80
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-pressure")
    facts_t2 = [
        _make_fact(FactType.OPERATION_FREQUENCY, "80", unit="架次/日",
                   source_text="改成80架次",
                   operation=FactOperation.UPDATE),
    ]
    res_t2 = resolver.resolve_from_facts(
        facts=facts_t2, segments=[seg], state=state,
        message="t2", turn_type="update",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-pressure",
            turn_index=1, message="t2",
            response=_build_mock_response("reanalyze"),
            tracked_facts=res_t2.tracked_facts,
        )
        await s.commit()

    # Turn 3: UNSET aircraft + KEEP payload
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-pressure")
    facts_t3 = [
        _make_fact(FactType.AIRCRAFT_TYPE, "多旋翼", source_text="飞机不要定了",
                   operation=FactOperation.UNSET),
        _make_fact(FactType.PAYLOAD, "20", unit="kg", source_text="载重20公斤",
                   operation=FactOperation.KEEP),
    ]
    res_t3 = resolver.resolve_from_facts(
        facts=facts_t3, segments=[seg], state=state,
        message="t3", turn_type="update",
    )
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        await store.save_from_turn(
            conversation_id="conv-pressure",
            turn_index=2, message="t3",
            response=_build_mock_response("reanalyze"),
            tracked_facts=res_t3.tracked_facts,
        )
        await s.commit()

    # Turn 4: UPDATE time 09:00-17:00 → 14:00-20:00
    async with session_factory() as s:
        store = ConversationStateStore(ConversationStateRepository(s))
        state = await store.load("conv-pressure")
    facts_t4 = [
        _make_fact(FactType.TIME_WINDOW, "14:00-20:00", unit="时间",
                   source_text="14:00到20:00",
                   operation=FactOperation.UPDATE),
    ]
    res_t4 = resolver.resolve_from_facts(
        facts=facts_t4, segments=[seg], state=state,
        message="t4", turn_type="update",
    )

    await engine.dispose()

    # --- Final state verification ---
    active = [f for f in res_t4.tracked_facts
              if f.status == TrackedFactStatus.ACTIVE]

    # freq=80 ACTIVE, freq=30 NOT ACTIVE
    freq_80 = [f for f in active if f.fact.fact_type == FactType.OPERATION_FREQUENCY
               and f.fact.raw_value == "80"]
    assert len(freq_80) == 1, "freq=80 should be ACTIVE"

    freq_30_active = [f for f in active
                      if f.fact.fact_type == FactType.OPERATION_FREQUENCY
                      and f.fact.raw_value == "30"]
    assert len(freq_30_active) == 0, "freq=30 must NOT be ACTIVE"

    # aircraft → UNSET (one ACTIVE fact with operation=UNSET)
    ac_all = [f for f in res_t4.tracked_facts
              if f.fact.fact_type == FactType.AIRCRAFT_TYPE]
    ac_unsets = [f for f in ac_all if f.fact.operation == FactOperation.UNSET]
    assert len(ac_unsets) == 1, (
        f"Expected 1 UNSET aircraft fact, got {len(ac_unsets)}"
    )
    # No aircraft fact with operation=ADD should be ACTIVE
    ac_adds = [f for f in ac_all if f.fact.operation == FactOperation.ADD
               and f.status == TrackedFactStatus.ACTIVE]
    assert len(ac_adds) == 0, (
        f"No ADD aircraft should be ACTIVE after UNSET, got {len(ac_adds)}"
    )

    # time 14:00-20:00 ACTIVE
    time_active = [f for f in active if f.fact.fact_type == FactType.TIME_WINDOW]
    time_14 = [f for f in time_active if f.fact.raw_value == "14:00-20:00"]
    assert len(time_14) == 1, "time=14:00-20:00 should be ACTIVE"

    # time 09:00-17:00 NOT ACTIVE
    time_09 = [f for f in active if f.fact.fact_type == FactType.TIME_WINDOW
               and f.fact.raw_value == "09:00-17:00"]
    assert len(time_09) == 0, "time=09:00-17:00 must NOT be ACTIVE"

    # payload=20 still ACTIVE
    pay_active = [f for f in active if f.fact.fact_type == FactType.PAYLOAD]
    assert len(pay_active) == 1, "payload=20 should still be ACTIVE"

    assert len(res_t4.requirements) >= 1, "Must produce requirements"
    assert not res_t4.unresolved_operations, (
        f"All operations should resolve. Unresolved: {res_t4.unresolved_operations}"
    )
