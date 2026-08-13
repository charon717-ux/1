"""Fact-based deterministic requirement resolution for the conversation agent (F2.9.3).

The resolver operates on LLM-extracted ``AtomicFact`` objects and
reconstructs the complete, current requirement set:

* ``analyze``  — group initial facts into requirements deterministically
* ``reanalyze`` — start from the stored ConversationState and apply
  delta operations (update / unset / remove / keep)

Core design:
- Facts → Requirements via grouping rules (priority-ordered, not blob-merged)
- Multi-turn deltas flow through fact operation semantics
- Segment-level coverage audit ensures no input is silently dropped
- Capacity overflow is explicit, never silent truncation

The old marker-based ``split_initial`` / ``_TASK_MARKERS`` / ``_blank_line_split``
path is fully removed. Input segmentation (structural boundaries) is handled
by ``DeterministicInputSegmenter``; semantic understanding is the LLM's job.
"""

from __future__ import annotations

import logging
import re
from uuid import uuid4

from app.constants import MAX_REQUIREMENTS
from app.domain.input_segmentation import Segment
from app.schemas.atomic_fact import (
    AtomicFact,
    CoverageReport,
    FactModality,
    FactOperation,
    FactType,
    SegmentCoverage,
    SegmentDisposition,
    TrackedFact,
    TrackedFactStatus,
)
from app.schemas.conversation_state import ConversationState

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Instruction detection patterns (for segment disposition)
# ---------------------------------------------------------------------------

_INSTRUCTION_PATTERNS: tuple[str, ...] = (
    "请分析",
    "请评估",
    "请给出",
    "请说明",
    "请判断",
    "请检查",
    "请确认",
    "请比较",
    "请对比",
    "请提供",
    "请列出",
    "请解释",
    "请计算",
    "请核实",
    "请重新",
    "麻烦分析",
    "麻烦评估",
    "想请教",
    "想问问",
    "请帮我",
    "帮忙看看",
    "重新分析",
    "重新跑",
)

#: Context preamble patterns (background before the first task).
_CONTEXT_PATTERNS: tuple[str, ...] = (
    "我是",
    "我们",
    "我部门",
    "本单位",
    "我单位",
)


# ---------------------------------------------------------------------------
# Fact families for deterministic grouping (F2.9.3b P1)
# ---------------------------------------------------------------------------

#: Facts that describe the core operational parameters of a task.
#: Multiple CORE facts from the same actor/natural-language context
#: are grouped into one Requirement.
_CORE_OPERATION_FACTS: frozenset[FactType] = frozenset(
    {
        FactType.TASK_TYPE,
        FactType.OPERATION_FREQUENCY,
        FactType.TIME_WINDOW,
        FactType.ALTITUDE_CONSTRAINT,
        FactType.AIRCRAFT_TYPE,
        FactType.PAYLOAD,
    }
)

#: Facts that constrain HOW or WHERE an operation runs.
#: When they share an actor with a CORE group, they attach to that group.
_OPERATIONAL_CONSTRAINTS: frozenset[FactType] = frozenset(
    {
        FactType.ROUTE_CONSTRAINT,
        FactType.GEOGRAPHIC_CONSTRAINT,
        FactType.ENVIRONMENTAL_CONSTRAINT,
        FactType.SAFETY_REQUIREMENT,
    }
)

#: Facts that express governance relationships.
#: Not auto-grouped — each relational fact forms (or attaches to) its
#: own constraint/requirement.
_RELATIONAL_FACTS: frozenset[FactType] = frozenset(
    {
        FactType.TASK_PRIORITY,
        FactType.RESPONSIBILITY,
        FactType.APPROVAL_REQUIREMENT,
        FactType.REPORTING_REQUIREMENT,
        FactType.POLICY_REQUIREMENT,
        FactType.SOLUTION_PREFERENCE,
        FactType.GENERIC_REQUIREMENT,
        FactType.UNRESOLVED_FACT,
    }
)

_FACT_TYPE_LABELS: dict[FactType, str] = {
    FactType.TASK_TYPE: "任务类型",
    FactType.OPERATION_FREQUENCY: "运行频次",
    FactType.TIME_WINDOW: "执行时间",
    FactType.ALTITUDE_CONSTRAINT: "飞行高度",
    FactType.ROUTE_CONSTRAINT: "航线约束",
    FactType.GEOGRAPHIC_CONSTRAINT: "作业区域",
    FactType.AIRCRAFT_TYPE: "航空器类型",
    FactType.PAYLOAD: "载荷",
}


# ---------------------------------------------------------------------------
# Modality lexical cue normalization (F2.9.3b P2)
# ---------------------------------------------------------------------------

#: Ordered by priority — first matching cue wins.
#: Applied AFTER LLM extraction; only overrides when source_text
#: contains an explicit cue.
_MODALITY_CUES: list[tuple[FactModality, list[str]]] = [
    (FactModality.REQUIRED, ["必须", "务必", "要求", "不得", "严禁", "强制"]),
    (FactModality.PREFERRED, ["希望", "尽量", "最好", "优先考虑"]),
    (FactModality.PROPOSED, ["建议", "提议", "推荐"]),
    (
        FactModality.TENTATIVE,
        [
            "暂时",
            "暂定",
            "可以试试",
            "先考虑",
            "目前考虑",
            "尚未确定",
            "还没定",
            "不确定",
            "可能",
        ],
    ),
]

#: Cues that explicitly forbid a modality — useful when the LLM
#: incorrectly upgrades a concern to a hard requirement.
_MODALITY_NEGATIVE_CUES: dict[str, list[FactModality]] = {
    "比较担心": [FactModality.REQUIRED],
}


# ---------------------------------------------------------------------------
# Resolution result
# ---------------------------------------------------------------------------


class ResolutionResult:
    """The complete output of fact-based requirement resolution."""

    def __init__(
        self,
        requirements: list[str],
        tracked_facts: list[TrackedFact],
        coverage: CoverageReport,
        is_delta: bool = False,
        delta_summary: str | None = None,
        unresolved_operations: list[dict[str, object]] | None = None,
        modality_corrections: int = 0,
        all_operations_unresolved: bool = False,
    ) -> None:
        self.requirements = requirements
        self.tracked_facts = tracked_facts
        self.coverage = coverage
        self.is_delta = is_delta
        self.delta_summary = delta_summary
        #: UPDATE/UNSET/KEEP that could not be matched to an existing fact.
        self.unresolved_operations: list[dict[str, object]] = unresolved_operations or []
        #: Number of modality values corrected by deterministic cue matching.
        self.modality_corrections = modality_corrections
        #: F2.9.3d §八 fail-fast: every business update in this turn came back
        #: unresolved. The caller MUST NOT treat the turn as a successful
        #: analysis — it should enter the clarification path instead.
        self.all_operations_unresolved = all_operations_unresolved


# ---------------------------------------------------------------------------
# RequirementResolver
# ---------------------------------------------------------------------------


class RequirementResolver:
    """Stateless, deterministic reconstruction of the complete requirement set.

    Operates on ``AtomicFact`` objects rather than raw text. Grouping is
    deterministic and follows the priority order:
    1. Existing requirement identity
    2. Explicit task/object label
    3. Semantic subject/object
    4. Actor (soft signal only)
    5. Source proximity
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def resolve(
        self,
        *,
        action: str,
        message: str,
        state: ConversationState | None,
        hint: list[str] | None = None,
    ) -> list[str]:
        """Legacy synchronous API — maintained for backward compatibility.

        New callers should use ``resolve_from_facts()`` which takes
        already-extracted ``AtomicFact`` objects.
        """
        # When called without facts (legacy path from ConversationAgent before
        # fact extraction is wired), fall back to a simple split.
        if action == "reanalyze" and state is not None:
            existing = _existing_requirements(state)
            return self._simple_delta_apply(existing, message)
        return self._simple_initial_split(message, hint)

    def resolve_from_facts(
        self,
        *,
        facts: list[AtomicFact],
        segments: list[Segment],
        state: ConversationState | None,
        message: str,
        turn_type: str,
    ) -> ResolutionResult:
        """Full fact-based resolution with coverage audit.

        Args:
            facts: LLM-extracted atomic facts.
            segments: Deterministic input segments.
            state: Previous conversation state (None for first turn).
            message: The full user message for context.
            turn_type: "initial" | "update" | "clarification" | "removal".
        """
        # Step 0: Deterministic modality normalization (F2.9.3b P2)
        modality_corrections = 0
        for fact in facts:
            if _normalize_modality(fact):
                modality_corrections += 1

        # Step 1: Build tracked facts from extracted AtomicFacts + existing state
        tracked, unresolved_ops = self._build_tracked_facts(facts, state, turn_type, message)

        # F2.9.3d §八 fail-fast: if the turn carried business updates and every
        # one came back unresolved, this is NOT a successful analysis.
        all_ops_unresolved = bool(facts) and len(unresolved_ops) == len(facts)

        # Step 2: Group facts into requirements
        requirements = self._group_facts_into_requirements(tracked, state, message)

        # Step 3: Capacity check
        if len(requirements) > MAX_REQUIREMENTS:
            from app.agents.fact_extractor import CapacityExceededError

            raise CapacityExceededError(
                identified_count=len(requirements),
                max_supported=MAX_REQUIREMENTS,
                suggestion="请缩小输入范围或分批提交",
            )

        # Step 4: Segment coverage audit
        coverage = self._build_coverage_report(
            segments=segments,
            facts=tracked,
            requirements=requirements,
        )

        # Step 5: Convert requirements to text form
        req_texts = self._requirements_to_texts(requirements, tracked)

        # Step 6: Delta summary
        delta_summary = None
        is_delta = turn_type != "initial"
        if is_delta:
            delta_summary = self._build_delta_summary(tracked, state)

        return ResolutionResult(
            requirements=req_texts,
            tracked_facts=tracked,
            coverage=coverage,
            is_delta=is_delta,
            delta_summary=delta_summary,
            unresolved_operations=unresolved_ops if unresolved_ops else None,
            modality_corrections=modality_corrections,
            all_operations_unresolved=all_ops_unresolved,
        )

    # ------------------------------------------------------------------
    # Tracked fact construction
    # ------------------------------------------------------------------

    def _build_tracked_facts(
        self,
        facts: list[AtomicFact],
        state: ConversationState | None,
        turn_type: str,
        message: str = "",
    ) -> tuple[list[TrackedFact], list[dict[str, object]]]:
        """Convert extracted AtomicFacts into TrackedFacts with lifecycle.

        For update turns: match incoming facts against existing TrackedFacts
        in the state to apply the correct operation semantics.

        **P0 Guard (F2.9.3b):** UPDATE / UNSET / KEEP operations MUST find
        a match in the existing state. If no match is found, the operation
        is flagged as unresolved rather than silently creating a new
        orphan fact/requirement.  Only ADD can introduce new facts.

        Args:
            message: The full user message, passed through to
                ``_find_matching_fact`` for entity-level disambiguation.
        """
        existing_facts: list[TrackedFact] = list(state.facts) if state and state.facts else []
        turn_index = (state.turn_index + 1) if state else 0

        tracked: list[TrackedFact] = []
        unresolved: list[dict[str, object]] = []

        for fact in facts:
            tf_id = uuid4().hex[:12]
            tf = TrackedFact(
                id=tf_id,
                fact=fact,
                status=TrackedFactStatus.ACTIVE,
                turn_added=turn_index,
                requirement_index=None,
            )

            op = fact.operation
            if op == FactOperation.UPDATE:
                # F2.9.3d §二: an UPDATE is only a real UPDATE when the
                # fact_type already has an ACTIVE fact. Otherwise it is a
                # FIRST ASSIGNMENT (Case 2) or unresolved (Cases 3/4/5).
                active_of_type = [
                    ef
                    for ef in existing_facts
                    if ef.status == TrackedFactStatus.ACTIVE and ef.fact.fact_type == fact.fact_type
                ]
                if active_of_type:
                    matched = self._find_matching_fact(fact, existing_facts, message)
                    if matched:
                        matched.status = TrackedFactStatus.SUPERSEDED
                        matched.superseded_by = tf_id
                        tf.requirement_index = matched.requirement_index
                    else:
                        # Case 4: multiple same-type ACTIVE facts, no unique
                        # match → genuine ambiguity, NOT a silent drop.
                        unresolved.append(
                            {
                                "operation": "update",
                                "fact_type": fact.fact_type.value,
                                "raw_value": fact.raw_value,
                                "reason": (
                                    "Multiple ACTIVE facts of this type; "
                                    "cannot uniquely determine the target"
                                ),
                            }
                        )
                        continue  # Do NOT add to tracked
                else:
                    # Case 2: fact_type absent from the effective state.
                    # FIRST ASSIGNMENT iff a unique Requirement is
                    # determinable; otherwise unresolved (Cases 3/5).
                    target_idx, reason = self._resolve_first_assignment_target(fact, existing_facts)
                    if target_idx is not None:
                        # Reclassify as a first assignment (ADD) into the
                        # uniquely-identified Requirement.
                        tf.fact.operation = FactOperation.ADD
                        tf.requirement_index = target_idx
                    else:
                        unresolved.append(
                            {
                                "operation": "update",
                                "fact_type": fact.fact_type.value,
                                "raw_value": fact.raw_value,
                                "reason": reason or "Cannot determine target Requirement",
                            }
                        )
                        continue  # Do NOT add to tracked
            elif op == FactOperation.UNSET:
                matched = self._find_matching_fact(fact, existing_facts, message)
                if matched:
                    matched.status = TrackedFactStatus.UNSET
                    matched.superseded_by = tf_id
                    tf.requirement_index = matched.requirement_index
                else:
                    # P0: UNSET without existing match → unresolved
                    unresolved.append(
                        {
                            "operation": "unset",
                            "fact_type": fact.fact_type.value,
                            "raw_value": fact.raw_value,
                            "reason": "No matching ACTIVE fact found in existing state",
                        }
                    )
                    continue  # Do NOT add to tracked
            elif op == FactOperation.REMOVE:
                matched = self._find_matching_fact(fact, existing_facts, message)
                if matched:
                    matched.status = TrackedFactStatus.REMOVED
                    matched.turn_removed = turn_index
                else:
                    unresolved.append(
                        {
                            "operation": "remove",
                            "fact_type": fact.fact_type.value,
                            "raw_value": fact.raw_value,
                            "reason": "No matching ACTIVE fact found in existing state",
                        }
                    )
                continue  # REMOVE never adds a new fact to tracked
            elif op == FactOperation.KEEP:
                matched = self._find_matching_fact(fact, existing_facts, message)
                if matched:
                    tf = matched  # Keep the existing fact as-is
                else:
                    unresolved.append(
                        {
                            "operation": "keep",
                            "fact_type": fact.fact_type.value,
                            "raw_value": fact.raw_value,
                            "reason": "No matching ACTIVE fact found in existing state",
                        }
                    )
                    continue  # Do NOT add to tracked
            # ADD: always allowed to create new facts, or default fallthrough

            tracked.append(tf)

        # Preserve facts from previous state that weren't already carried into
        # this turn's tracked set (matched via identity, since matched facts may
        # be mutated in place — e.g. KEEP reuses the object).
        carried_ids = {id(tf) for tf in tracked}
        for ef in existing_facts:
            if id(ef) in carried_ids:
                continue
            if ef.status == TrackedFactStatus.ACTIVE and not any(
                tf.fact.fact_type == ef.fact.fact_type and tf.fact.subject == ef.fact.subject
                for tf in tracked
            ):
                tracked.append(ef)
            elif ef.status == TrackedFactStatus.SUPERSEDED:
                # F2.9.3c export: preserve SUPERSEDED facts so the coordination
                # history (before value + superseded_by) survives for
                # DeliveryExportBuilder's 协调修改记录 section. UNSET/REMOVED
                # tombstones are carried by their own successor fact alone —
                # the export renders neither, so re-adding the mutated originals
                # would only duplicate state. They never render as active
                # constraints — _is_effective_positive filters them out of
                # requirement grouping.
                tracked.append(ef)

        return tracked, unresolved

    # ------------------------------------------------------------------
    # Fact grouping → requirements
    # ------------------------------------------------------------------

    def _group_facts_into_requirements(
        self,
        tracked_facts: list[TrackedFact],
        state: ConversationState | None,
        message: str = "",
    ) -> list[list[TrackedFact]]:
        """Group tracked facts into requirements following priority rules.

        Grouping priority (hard rules first):
        1. Existing requirement identity (fact.requirement_index)
        2. Explicit task/object label (detected in fact text)
        2.5. Fact-family grouping (CORE/OPERATIONAL/RELATIONAL)
        3. Semantic subject (fact.subject)
        4. Actor / department (SOFT signal only)
        5. Source proximity (adjacent facts in input)

        Anti-pattern: "same actor → merge" is explicitly forbidden.
        Two independent tasks from the same department stay separate.

        F2.9.3d §五: only EFFECTIVE POSITIVE facts (ACTIVE and not an UNSET
        tombstone) participate in grouping.  An UNSET tombstone expresses
        "user explicitly set the field to undetermined" — it must stay in
        ConversationState but must never render as a constraint.
        """
        active = [f for f in tracked_facts if _is_effective_positive(f)]
        if not active:
            return []

        # Priority 1: Respect existing requirement_index assignments
        index_groups: dict[int | None, list[TrackedFact]] = {}
        unassigned: list[TrackedFact] = []
        for f in active:
            if f.requirement_index is not None:
                index_groups.setdefault(f.requirement_index, []).append(f)
            else:
                unassigned.append(f)

        # Priority 2: Group by explicit task label
        task_groups: dict[str, list[TrackedFact]] = {}
        still_unassigned: list[TrackedFact] = []
        for f in unassigned:
            label = self._explicit_task_label(f)
            if label:
                task_groups.setdefault(label, []).append(f)
            else:
                still_unassigned.append(f)

        # Priority 2.5: Fact-family grouping (F2.9.3b P1)
        # Group CORE_OPERATION_FACTS by actor, then attach OPERATIONAL_CONSTRAINTS
        # of the same actor to the same group.
        family_groups: dict[str, list[TrackedFact]] = {}
        still_after_family: list[TrackedFact] = []

        # Collect CORE facts by actor
        core_by_actor: dict[str, list[TrackedFact]] = {}
        non_core: list[TrackedFact] = []
        for f in still_unassigned:
            if f.fact.fact_type in _CORE_OPERATION_FACTS:
                actor = f.fact.actor or "__no_actor__"
                core_by_actor.setdefault(actor, []).append(f)
            else:
                non_core.append(f)

        # Group CORE facts sharing an actor
        for actor, core_group in core_by_actor.items():
            if len(core_group) >= 2:
                family_groups[f"core:{actor}"] = list(core_group)
            else:
                # Single CORE fact — pass through
                non_core.extend(core_group)

        # Attach OPERATIONAL_CONSTRAINTS of the same actor to existing groups.
        # **Actor boundary (F2.9.3 final):** when two facts have different
        # explicit actors, they MUST NOT be merged.  An operational constraint
        # only attaches to a core group with the SAME actor.
        for f in non_core:
            if f.fact.fact_type in _RELATIONAL_FACTS:
                still_after_family.append(f)
                continue
            actor = f.fact.actor or "__no_actor__"
            group_key = f"core:{actor}"
            if group_key in family_groups:
                family_groups[group_key].append(f)
            elif f.fact.fact_type in _OPERATIONAL_CONSTRAINTS:
                # OPERATIONAL facts without a CORE anchor become their own group
                family_groups.setdefault(f"op:{actor}", []).append(f)
            else:
                still_after_family.append(f)

        still_unassigned = still_after_family

        # Priority 3: Group by semantic subject
        # **Actor boundary (F2.9.3 final):** facts with the same subject but
        # different explicit actors MUST NOT be merged.  Each (subject, actor)
        # pair forms a separate group.
        subject_groups: dict[str, list[TrackedFact]] = {}
        final_unassigned: list[TrackedFact] = []
        for f in still_unassigned:
            subj = f.fact.subject
            if subj:
                actor_key = f.fact.actor or "__no_actor__"
                group_key = f"{subj}::{actor_key}"
                subject_groups.setdefault(group_key, []).append(f)
            else:
                final_unassigned.append(f)

        # Priority 4: Actor as soft signal — group ONLY when facts are otherwise
        # ungrouped AND have different actors from already-grouped facts
        actor_groups: dict[str, list[TrackedFact]] = {}
        for f in final_unassigned:
            actor = f.fact.actor or "__no_actor__"
            actor_groups.setdefault(actor, []).append(f)

        # Assemble groups
        result: list[list[TrackedFact]] = []

        # Existing-indexed groups (sorted by index for stability)
        index_keys = [k for k in index_groups if k is not None]
        for idx in sorted(index_keys):
            result.append(index_groups[idx])

        # Task-labeled groups
        for _label, group in sorted(task_groups.items()):
            result.append(group)

        # Fact-family groups (F2.9.3b P1.5)
        for _key, group in sorted(family_groups.items()):
            result.append(group)

        # Subject groups
        for _subj, group in sorted(subject_groups.items()):
            result.append(group)

        # Actor groups (only when multiple facts share an actor)
        for _actor, group in sorted(actor_groups.items()):
            if len(group) > 1:
                result.append(group)
            else:
                # Single-fact requirement
                result.append(group)

        # Assign requirement_index to each fact
        for req_idx, group in enumerate(result):
            for f in group:
                f.requirement_index = req_idx

        return result

    # ------------------------------------------------------------------
    # Requirement text generation
    # ------------------------------------------------------------------

    def _requirements_to_texts(
        self,
        groups: list[list[TrackedFact]],
        all_facts: list[TrackedFact],
    ) -> list[str]:
        """Convert fact groups into natural-language requirement texts."""
        texts: list[str] = []
        for group in groups:
            parts: list[str] = []
            for tf in group:
                f = tf.fact
                if f.raw_value:
                    value = _format_fact_value(f.raw_value, f.unit)
                    identity = " ".join(item for item in (f.actor, f.subject) if item).strip()
                    label = _FACT_TYPE_LABELS.get(f.fact_type, f.fact_type.value)
                    parts.append(f"{identity} {label}：{value}".strip())
                else:
                    parts.append(f.source_text.strip())
            text = "；".join(parts)
            if text:
                texts.append(text)
        return texts

    # ------------------------------------------------------------------
    # Segment coverage audit
    # ------------------------------------------------------------------

    def _build_coverage_report(
        self,
        *,
        segments: list[Segment],
        facts: list[TrackedFact],
        requirements: list[list[TrackedFact]],
    ) -> CoverageReport:
        """Build a segment-level coverage report.

        Each segment gets a disposition:
        - covered_by_fact: ≥1 fact references this segment
        - instruction: segment matches instruction patterns
        - context: preamble/background before first task
        - unresolved: none of the above
        """
        coverage_segments: list[SegmentCoverage] = []
        unaccounted: list[SegmentCoverage] = []
        fact_traceability: dict[str, list[int]] = {}

        # Build reverse index: fact_index → set of segment indices
        if segments:
            for fi, tf in enumerate(facts):
                seg_id = tf.fact.segment_id
                for si, seg in enumerate(segments):
                    if seg.segment_id == seg_id:
                        fact_traceability.setdefault(str(fi), []).append(si)

        instruction_count = 0
        for si, seg in enumerate(segments):
            # Check: does any fact reference this segment?
            referencing: list[int] = []
            for fi_str, seg_indices in fact_traceability.items():
                if si in seg_indices:
                    referencing.append(int(fi_str))

            if referencing:
                disposition = SegmentDisposition.COVERED_BY_FACT
            elif self._is_instruction_segment(seg):
                disposition = SegmentDisposition.INSTRUCTION
                instruction_count += 1
            elif self._is_context_segment(seg, si, segments):
                disposition = SegmentDisposition.CONTEXT
            else:
                disposition = SegmentDisposition.UNRESOLVED

            sc = SegmentCoverage(
                segment_id=seg.segment_id,
                segment_text_preview=seg.text[:200],
                disposition=disposition,
                referencing_fact_indices=referencing,
                reason=None
                if disposition != SegmentDisposition.UNRESOLVED
                else (
                    "No fact references this segment and it does not match "
                    "instruction or context patterns"
                ),
            )
            coverage_segments.append(sc)
            if disposition == SegmentDisposition.UNRESOLVED:
                unaccounted.append(sc)

        total = len(segments)
        denominator = total - instruction_count if total > instruction_count else 1
        covered = total - instruction_count - len(unaccounted)
        segment_coverage = max(0.0, min(1.0, covered / denominator)) if denominator > 0 else 1.0

        return CoverageReport(
            total_segments=total,
            segments=coverage_segments,
            segment_coverage=segment_coverage,
            unaccounted_count=len(unaccounted),
            unaccounted_segments=unaccounted,
            fact_traceability=fact_traceability,
            is_complete=len(unaccounted) == 0,
        )

    # ------------------------------------------------------------------
    # Legacy fallback (simple text-based, used when facts not yet wired)
    # ------------------------------------------------------------------

    def _simple_initial_split(self, message: str, hint: list[str] | None) -> list[str]:
        """Simple text-based split for legacy callers without fact extraction."""
        text = message.strip()
        # Split on blank lines
        blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
        if len(blocks) > 1:
            return blocks[:MAX_REQUIREMENTS]
        if hint:
            return hint[:MAX_REQUIREMENTS]
        return [text]

    def _simple_delta_apply(self, existing: list[str], message: str) -> list[str]:
        """Simple delta application for legacy callers.

        Handles basic update/unset/keep patterns detected via regex.
        """
        result = list(existing)
        changed = False

        # Detect unset patterns
        unset_patterns = [
            r"(?:暂时|先|就)\s*(?:不要|不定|不确定|先不)\s*(?:了|定|要|确定)?\s*([^，。；\n]+)",
        ]
        for pat in unset_patterns:
            m = re.search(pat, message)
            if m:
                target_text = m.group(1).strip()
                for i, req in enumerate(result):
                    if target_text in req:
                        result[i] = req + "（暂未确定）"
                        changed = True

        # Detect keep patterns
        keep_patterns = [
            r"(?:还是|保持不变|继续|照旧)\s*([^，。；\n]+)",
        ]
        for pat in keep_patterns:
            m = re.search(pat, message)
            if m:
                changed = True  # Explicit keep = no change needed, but it's a delta

        # Detect update patterns (numeric changes)
        update_patterns = [
            r"(?:改成|调整为|提高到|降低到|变为|改为|改成)\s*(\d+)",
        ]
        for pat in update_patterns:
            m = re.search(pat, message)
            if m:
                new_val = m.group(1)
                # Find which requirement to update
                for i, req in enumerate(result):
                    # Simple numeric replacement in the target requirement
                    param_kw = ("架次", "频率", "次", "载重", "公斤", "米", "高度")
                    if any(kw in message for kw in param_kw):
                        # Detect the old number and replace
                        old_match = re.search(r"(\d+)", req)
                        if old_match:
                            result[i] = req.replace(old_match.group(1), new_val)
                            changed = True
                            break

        return result if changed else result[:MAX_REQUIREMENTS]

    # ------------------------------------------------------------------
    # Grouping helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _find_matching_fact(
        fact: AtomicFact,
        existing: list[TrackedFact],
        message: str = "",
    ) -> TrackedFact | None:
        """Find the best-matching existing tracked fact for update/unset/remove/keep.

        Match priority (F2.9.3b):
        1. Same fact_type + same subject (strongest semantic signal)
        2. Same fact_type + same actor (cross-turn actor match)
        3. Same fact_type + source text overlap
        4. Only ONE active candidate of this fact_type → deterministic match
        5. Message-level entity disambiguation (uses full user message to
           match entity mentions against existing facts' requirement groups)
        6. Multiple candidates with insufficient signal → no match (unresolved)
        """
        active_of_type = [
            ef
            for ef in existing
            if ef.status == TrackedFactStatus.ACTIVE and ef.fact.fact_type == fact.fact_type
        ]

        if not active_of_type:
            return None

        # Priority 4: Single active candidate → deterministic match
        if len(active_of_type) == 1:
            return active_of_type[0]

        # Pre-compute per-requirement message relevance for entity disambiguation.
        # For each requirement group, check if any of its facts' actor/subject/
        # source_text has entity overlap with the user message.
        req_message_bonus: dict[int, int] = {}
        if message:
            for ef in existing:
                if ef.requirement_index is None:
                    continue
                current = req_message_bonus.get(ef.requirement_index, 0)
                # Actor mention in message
                if ef.fact.actor and _entity_overlap(ef.fact.actor, message):
                    current = max(current, 2)
                # Subject mention in message
                if ef.fact.subject and _entity_overlap(ef.fact.subject, message):
                    current = max(current, 3)
                # Source text overlap with message
                if _text_overlap(ef.fact.source_text, message) > 0.12:
                    current = max(current, 1)
                req_message_bonus[ef.requirement_index] = current

        # Score candidates for disambiguation
        best: TrackedFact | None = None
        best_score = 0
        ambiguous = False

        for ef in active_of_type:
            score = 0
            # Priority 1: subject match
            if ef.fact.subject and fact.subject and ef.fact.subject == fact.subject:
                score += 3
            # Priority 2: actor match
            if ef.fact.actor and fact.actor and ef.fact.actor == fact.actor:
                score += 2
            # Priority 3: source text overlap
            if fact.source_text and ef.fact.source_text:
                overlap = _text_overlap(fact.source_text, ef.fact.source_text)
                if overlap > 0.2:
                    score += 1
            # Priority 5: message-level entity disambiguation
            if message and ef.requirement_index is not None:
                score += req_message_bonus.get(ef.requirement_index, 0)

            if score > best_score:
                best_score = score
                best = ef
                ambiguous = False
            elif score == best_score and score > 0 and best is not None:
                # F2.9.3d Case 4: an equal, non-zero score across multiple
                # candidates means we cannot uniquely determine the target.
                # HOWEVER: when both candidates belong to the SAME requirement
                # group (same requirement_index), updating either is equivalent
                # — this is NOT ambiguous. Only cross-group ties are ambiguous.
                if ef.requirement_index != best.requirement_index:
                    ambiguous = True

        # Match if there's exactly one best candidate with some signal
        # (factor type match alone is not enough when multiple candidates
        # exist — need subject/actor/overlap, and NO tie).
        if best is None or best_score < 1 or ambiguous:
            return None
        return best

    @staticmethod
    def _explicit_task_label(fact: TrackedFact) -> str | None:
        """Detect an explicit task label from the fact's source text.

        Examples: "任务A", "任务1", "物流配送任务", "公安巡检任务"
        """
        return _match_task_label(fact.fact.source_text)

    # ------------------------------------------------------------------
    # F2.9.3d first-assignment identity (UPDATE on a missing field)
    # ------------------------------------------------------------------

    def _resolve_first_assignment_target(
        self,
        fact: AtomicFact,
        existing_facts: list[TrackedFact],
    ) -> tuple[int | None, str | None]:
        """Resolve which Requirement an unmatched UPDATE first-assigns to.

        **Case 2 (FIRST ASSIGNMENT):** the fact_type is absent from the
        effective state.  The target Requirement must be uniquely
        determinable from the current state, using the SAME identity signals
        the grouping pipeline already relies on:

        - exactly ONE business Requirement currently exists, OR
        - exactly one Requirement matches by subject / actor / task label.

        **Forbidden (§二):** never auto-create a new Requirement just to
        avoid unresolved; never blind UPDATE→ADD fallback.

        Returns ``(requirement_index, None)`` on success, or
        ``(None, reason)`` when the target cannot be uniquely determined.
        """
        groups = self._current_requirement_groups(existing_facts)
        if not groups:
            return None, "No existing Requirement to assign to"
        if len(groups) == 1:
            return 0, None

        matches: set[int] = set()
        for idx, group in enumerate(groups):
            if self._fact_identifies_group(fact, group):
                matches.add(idx)
        if len(matches) == 1:
            return matches.pop(), None
        if len(matches) > 1:
            return None, "Ambiguous: fact identity matches multiple Requirements"
        return None, "Cannot determine target Requirement (no identity match)"

    def _current_requirement_groups(
        self,
        existing_facts: list[TrackedFact],
    ) -> list[list[TrackedFact]]:
        """Project the current effective facts into Requirement groups.

        Uses shallow copies so the persisted ``requirement_index`` values are
        not mutated.  UNSET tombstones are excluded (F2.9.3d §五).  The result
        mirrors exactly what ``_group_facts_into_requirements`` would produce
        for this turn — so a first-assigned fact stays in the same Requirement
        as the facts it identifies with.
        """
        positive = [
            ef.model_copy(deep=False) for ef in existing_facts if _is_effective_positive(ef)
        ]
        return self._group_facts_into_requirements(positive, state=None, message="")

    @staticmethod
    def _fact_identifies_group(
        fact: AtomicFact,
        group: list[TrackedFact],
    ) -> bool:
        """Does this fact's identity unambiguously point at this group?

        Identity signals mirror the grouping priorities: subject, actor,
        and explicit task label.
        """
        if fact.subject:
            for ef in group:
                if ef.fact.subject and ef.fact.subject == fact.subject:
                    return True
        if fact.actor:
            for ef in group:
                if ef.fact.actor and ef.fact.actor == fact.actor:
                    return True
        label = _match_task_label(fact.source_text)
        if label:
            for ef in group:
                if _match_task_label(ef.fact.source_text) == label:
                    return True
        return False

    @staticmethod
    def _is_instruction_segment(seg: Segment) -> bool:
        """Check if a segment is purely an instruction (not business content)."""
        text = seg.text.strip()
        if len(text) > 200:
            return False  # Long text with instructions mixed in = not pure instruction
        return any(phrase in text for phrase in _INSTRUCTION_PATTERNS)

    @staticmethod
    def _is_context_segment(seg: Segment, seg_index: int, all_segments: list[Segment]) -> bool:
        """Check if a segment is preamble/background context."""
        if seg_index > 0:
            return False  # Context is only the first segment
        text = seg.text.strip()
        return any(phrase in text for phrase in _CONTEXT_PATTERNS) and len(text) < 150

    @staticmethod
    def _build_delta_summary(
        tracked: list[TrackedFact],
        state: ConversationState | None,
    ) -> str | None:
        """Build a human-readable summary of what changed in this delta."""
        if state is None:
            return None
        parts: list[str] = []
        superseded = [f for f in tracked if f.status == TrackedFactStatus.SUPERSEDED]
        unset_facts = [f for f in tracked if f.status == TrackedFactStatus.UNSET]
        removed = [f for f in tracked if f.status == TrackedFactStatus.REMOVED]
        # F2.9.3d: UNSET tombstones are not "new positive facts".
        new_facts = [
            f
            for f in tracked
            if f.status == TrackedFactStatus.ACTIVE
            and f.fact.operation != FactOperation.UNSET
            and f.turn_added > 0
        ]

        if superseded:
            for f in superseded:
                parts.append(f"'{f.fact.raw_value or f.fact.source_text[:30]}' → 已更新")
        if unset_facts:
            for f in unset_facts:
                parts.append(f"'{f.fact.raw_value or f.fact.source_text[:30]}' → 已取消设定")
        if removed:
            for f in removed:
                parts.append(f"'{f.fact.raw_value or f.fact.source_text[:30]}' → 已移除")
        if new_facts:
            parts.append(f"新增 {len(new_facts)} 条事实")

        return "；".join(parts) if parts else None


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _existing_requirements(state: ConversationState | None) -> list[str]:
    if state is None:
        return []
    return [r.original_text for r in state.requirements if r.original_text]


def _match_task_label(text: str) -> str | None:
    """Detect an explicit task label from text.

    Examples: "任务A", "任务1", "物流配送任务", "公安巡检任务"
    """
    m = re.search(r"任务\s*[A-Za-z0-9一二三四五六七八九十]+", text)
    if m:
        return m.group(0)
    m = re.search(r"(\S{2,6}(?:任务|项目))", text)
    if m:
        return m.group(0)
    return None


def _is_effective_positive(tf: TrackedFact) -> bool:
    """F2.9.3d §五 effective-current-facts projection.

    ``True`` only for ACTIVE facts that are NOT an UNSET tombstone.  An
    UNSET tombstone expresses "user explicitly set the field to
    undetermined" — it persists in ConversationState but is not a positive
    constraint and must never reach requirement text / the pipeline.
    """
    return tf.status == TrackedFactStatus.ACTIVE and tf.fact.operation != FactOperation.UNSET


def _format_fact_value(raw_value: str, unit: str | None) -> str:
    if not unit or unit in raw_value:
        return raw_value
    qualifier = re.fullmatch(r"(.+?)(以下|以内|以上|以外)", raw_value)
    if qualifier:
        return f"{qualifier.group(1)}{unit}{qualifier.group(2)}"
    return f"{raw_value}{unit}"


def _text_overlap(a: str, b: str) -> float:
    """Compute character-set overlap ratio between two strings."""
    if not a or not b:
        return 0.0
    set_a = set(a)
    set_b = set(b)
    if not set_a or not set_b:
        return 0.0
    intersection = set_a & set_b
    return len(intersection) / min(len(set_a), len(set_b))


def _entity_overlap(entity: str, message: str) -> bool:
    """Check if any meaningful part of the entity string appears in the message.

    Used for cross-turn entity disambiguation: when the user says
    "把物流配送的飞行高度改成80米以下", we need to match "物流配送" against
    existing facts whose actor="物流部门" or subject="物流配送".

    Strategy: first try full-string containment; if that fails, check
    overlapping 2-gram substrings (effective for Chinese text).
    """
    if not entity or not message:
        return False
    if entity in message:
        return True
    # For Chinese text, check if any 2-character substring of entity
    # appears in the message. This catches cases like entity="物流部门"
    # vs message containing "物流配送" — the "物流" substring matches.
    for i in range(len(entity) - 1):
        bigram = entity[i : i + 2]
        if len(bigram) >= 2 and bigram in message:
            return True
    return False


# ---------------------------------------------------------------------------
# Modality normalization (F2.9.3b P2)
# ---------------------------------------------------------------------------


def _normalize_modality(fact: AtomicFact) -> bool:
    """Apply deterministic modality cue matching to correct LLM modality.

    Checks the fact's ``source_text`` for explicit lexical cues and overrides
    the LLM-assigned modality when a strong, unambiguous cue is found.

    Returns ``True`` if the modality was changed.
    """
    source = fact.source_text
    original = fact.modality

    # Step 1: Check negative cues — explicitly forbid certain modalities
    for cue_word, forbidden in _MODALITY_NEGATIVE_CUES.items():
        if cue_word in source and fact.modality in forbidden:
            # Downgrade: if LLM incorrectly marked a concern as required,
            # reset to unknown and let positive cues re-classify.
            fact.modality = FactModality.UNKNOWN
            break

    # Step 2: Apply positive cues — first match wins (priority-ordered)
    for target_modality, cue_words in _MODALITY_CUES:
        for cue in cue_words:
            if cue in source:
                fact.modality = target_modality
                return fact.modality != original

    return fact.modality != original
