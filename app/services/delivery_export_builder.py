"""Builds ``DeliveryExportData`` from persisted ``ConversationState``.

Pure deterministic rendering — zero model calls, zero policy searches.
Designed to work even when the model provider is unavailable.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.schemas.atomic_fact import FactType, TrackedFact
from app.schemas.conversation_state import ConversationState, ExtractedRequirement
from app.schemas.delivery_export import (
    DeliveryExportData,
    ExportConflict,
    ExportCoordinationAction,
    ExportEvidence,
    ExportHistoryStage,
    ExportRequirement,
)
from app.services.operational_consistency import compare_snapshot_dimensions

# ---------------------------------------------------------------------------
# Label maps (same translation strategy as report_export.py)
# ---------------------------------------------------------------------------
_FINAL_STATUS_LABELS: dict[str, str] = {
    "completed": "分析完成",
    "waiting_for_human": "待人工确认",
    "needs_more_information": "信息不足",
    "manual_intervention_required": "需人工介入",
    "failed": "分析失败",
}

_RELATION_LABELS: dict[str, str] = {
    "duplicate": "重复需求",
    "spatial_conflict": "空间冲突",
    "temporal_conflict": "时间冲突",
    "resource_conflict": "资源冲突",
    "responsibility_conflict": "职责冲突",
    "policy_conflict": "政策冲突",
    "dependency": "依赖关系",
    "information_gap": "信息缺失",
    "objective_conflict": "目标冲突",
    "no_relation": "无关系",
    "insufficient_information": "信息不足",
}

_SEVERITY_LABELS: dict[str, str] = {
    "low": "低",
    "medium": "中",
    "high": "高",
    "critical": "严重",
}

_JUDGMENT_SOURCE_LABELS: dict[str, str] = {
    "rule": "确定性规则",
    "llm": "语义模型",
    "rule_and_llm": "规则+语义",
    "human": "人工",
}

_CONFLICT_STATUS_LABELS: dict[str, str] = {
    "original": "原始冲突",
    "active": "存在",
    "resolved": "已解除",
}

_FACT_TYPE_FIELD_LABELS: dict[str, str] = {
    "time_window": "时间窗口",
    "altitude_constraint": "高度约束",
    "geographic_constraint": "区域",
    "operation_frequency": "作业频次",
    "task_type": "任务类型",
}


class DeliveryExportBuilder:
    """Build a unified export viewmodel from persisted conversation state."""

    def build(self, state: ConversationState) -> DeliveryExportData:
        """Construct the full ``DeliveryExportData`` from *state*.

        Recording Blocker Fix: the report must express the full coordination
        arc INITIAL → UPDATE1 → UPDATE2 → FINAL, not just the final snapshot.
        ``snapshots[0]`` restores the original requirements/conflicts;
        ``snapshots[-1]`` is the final state; TrackedFact tombstones supply
        the coordination actions with before/after values.
        """
        snapshots = self._snapshot_history(state)
        initial_snapshot = snapshots[0] if snapshots else (state.last_analysis_snapshot or {})
        final_snapshot = snapshots[-1] if snapshots else (state.last_analysis_snapshot or {})
        now = datetime.now()

        # --- Requirements ---
        # ``requirements`` = FINAL state; ``original_requirements`` = INITIAL
        # state reconstructed from the first pipeline snapshot.
        requirements = self._build_requirements(
            state.requirements,
            final_snapshot,
            state.facts,
            stage_turn=None,
            is_final=True,
        )
        original_requirements = self._build_requirements(
            state.requirements,
            initial_snapshot,
            state.facts,
            stage_turn=0,
            is_final=False,
        )
        history_stages = self._build_history_stages(state, snapshots)

        # --- Conflicts ---
        original_conflicts = self._build_conflicts(
            initial_snapshot,
            original_requirements,
            status="original",
        )
        final_conflicts = self._build_final_conflicts(final_snapshot, requirements)

        # --- Coordination actions (from TrackedFact lifecycle) ---
        coordination_actions = self._build_coordination_actions(state.facts, snapshots)

        # --- Policy evidence ---
        # Merge adopted evidence from every persisted pipeline snapshot (never
        # re-calling a policy search). This keeps evidence adopted during
        # earlier analysis turns even if the FINAL snapshot re-review found
        # nothing new.
        policy_evidence = self._build_persisted_evidence(state)
        if not policy_evidence:
            policy_evidence = self._build_evidence(snapshots)

        # --- Pending items ---
        pending_items = self._build_pending_items(state, final_snapshot)

        # --- Analysis status ---
        final_status = final_snapshot.get("final_status", "unknown")
        if isinstance(final_status, str):
            analysis_status = final_status
        else:
            analysis_status = "unknown"

        return DeliveryExportData(
            project_title="济南市低空任务协同分析报告",
            conversation_id=state.conversation_id,
            generated_at=now,
            jurisdiction=state.primary_jurisdiction,
            requirements=requirements,
            original_requirements=original_requirements,
            original_conflicts=original_conflicts,
            final_conflicts=final_conflicts,
            coordination_actions=coordination_actions,
            history_stages=history_stages,
            policy_evidence=policy_evidence,
            pending_items=pending_items,
            analysis_status=analysis_status,
            analysis_status_label=_FINAL_STATUS_LABELS.get(analysis_status, analysis_status),
            requirement_count=len(requirements),
            original_conflict_count=len(original_conflicts),
            coordination_count=len(coordination_actions),
            final_conflict_count=len(final_conflicts),
            evidence_count=len(policy_evidence),
            departments=list(dict.fromkeys(r.department for r in requirements if r.department)),
        )

    # ------------------------------------------------------------------
    # Snapshot history
    # ------------------------------------------------------------------

    @staticmethod
    def _snapshot_history(state: ConversationState) -> list[dict[str, Any]]:
        """Return per-turn snapshot history, oldest → newest.

        Falls back to the single legacy snapshot when no history exists
        (pre-fix persisted states).
        """
        snapshots = list(state.analysis_snapshots) if state.analysis_snapshots else []
        if not snapshots and state.last_analysis_snapshot:
            snapshots = [state.last_analysis_snapshot]
        return snapshots

    # ------------------------------------------------------------------
    # Requirements
    # ------------------------------------------------------------------

    def _build_requirements(
        self,
        extracted: list[ExtractedRequirement],
        snapshot: dict[str, Any],
        facts: list[TrackedFact],
        *,
        stage_turn: int | None,
        is_final: bool,
    ) -> list[ExportRequirement]:
        """Build one snapshot without aligning turns by mutable array position."""
        normalized_list: list[dict[str, Any]] = snapshot.get("normalized_requirements", []) or []
        requirements: list[ExportRequirement] = []
        source_rows = normalized_list or [
            {
                "requirement_id": ext.draft_id or f"req-{ext.index}",
                "raw_text": ext.original_text,
                "department": "",
            }
            for ext in extracted
        ]
        ordered_rows = sorted(
            enumerate(source_rows),
            key=lambda item: self._original_requirement_index(
                extracted,
                facts,
                item[1],
                item[0],
            ),
        )
        for i, (source_index, nr) in enumerate(ordered_rows):
            department_value = nr.get("department", "") or ""
            if isinstance(department_value, dict):
                department_value = department_value.get("value", "")
            department = str(department_value)
            ext = self._match_extracted_requirement(extracted, department, nr)
            original_index = self._original_requirement_index(
                extracted,
                facts,
                nr,
                source_index,
            )
            if ext is None:
                ext = next((item for item in extracted if item.index == original_index), None)

            # Extract time window
            time_win = nr.get("time_window") or {}
            start_time = ""
            end_time = ""
            date_text = ""
            if isinstance(time_win, dict):
                st = time_win.get("start_time", "")
                et = time_win.get("end_time", "")
                start_time = str(st)[:5] if st else ""
                end_time = str(et)[:5] if et else ""
                sd = time_win.get("start_date", "")
                date_text = str(sd) if sd else ""

            time_fact = self._fact_at_stage(
                facts,
                FactType.TIME_WINDOW,
                department,
                stage_turn,
                fallback_index=original_index,
            )
            if not date_text and time_fact is not None:
                date_text = _extract_date(time_fact.fact.raw_value or "")

            # Extract spatial scope
            spatial = nr.get("spatial_scope") or {}
            area = ""
            if isinstance(spatial, dict):
                named = spatial.get("named_areas", []) or []
                if named:
                    area = "、".join(str(a) for a in named)
                elif spatial.get("description"):
                    area = str(spatial["description"])

            # Extract altitude from constraints or description
            min_alt: float | None = None
            max_alt: float | None = None
            alt_desc = ""
            raw_text = str(nr.get("raw_text", "") or (ext.original_text if ext else ""))
            constraints = nr.get("constraints", []) or []
            for c in constraints:
                c_str = str(c).lower() if c else ""
                if "米" in c_str or "m" in c_str:
                    alt_desc = str(c)
                    min_alt, max_alt = _parse_altitude(alt_desc)
                    break
            # Also try raw text for altitude
            if min_alt is None and max_alt is None:
                min_alt, max_alt = _parse_altitude(raw_text)

            task_type = str(nr.get("scenario_type", "") or "")
            if task_type.lower() in {"", "unknown", "未知"}:
                task_fact = self._fact_at_stage(
                    facts,
                    FactType.TASK_TYPE,
                    department,
                    stage_turn,
                    fallback_index=original_index,
                )
                task_type = _task_type_text(task_fact, raw_text)

            display_name = _requirement_display_name(department, task_type)

            display_text = _structured_requirement_text(
                department=department,
                task_type=task_type,
                date_text=date_text,
                start_time=start_time,
                end_time=end_time,
                area=area,
                altitude_description=alt_desc,
                fallback=raw_text,
            )

            requirements.append(
                ExportRequirement(
                    index=i,
                    requirement_id=nr.get("requirement_id", f"req-{i}"),
                    display_name=display_name,
                    department=str(department),
                    task_type=str(task_type),
                    area=area,
                    date_text=date_text,
                    start_time=start_time,
                    end_time=end_time,
                    min_altitude_m=min_alt,
                    max_altitude_m=max_alt,
                    altitude_description=alt_desc,
                    original_text=display_text[:4000],
                    status="final" if is_final else "active",
                    is_final=is_final,
                )
            )
        return requirements

    def _original_requirement_index(
        self,
        extracted: list[ExtractedRequirement],
        facts: list[TrackedFact],
        normalized: dict[str, Any],
        fallback_index: int,
    ) -> int:
        """Resolve presentation order from the immutable original input."""
        department_value = normalized.get("department", "") or ""
        if isinstance(department_value, dict):
            department_value = department_value.get("value", "")
        department = str(department_value).strip()
        matched = self._match_extracted_requirement(extracted, department, normalized)
        if matched is not None:
            return matched.index
        actor_indices = [
            item.requirement_index
            for item in facts
            if department
            and (item.fact.actor or "").strip() == department
            and item.requirement_index is not None
        ]
        if actor_indices:
            return min(actor_indices)
        return fallback_index

    @staticmethod
    def _match_extracted_requirement(
        extracted: list[ExtractedRequirement],
        department: str,
        normalized: dict[str, Any],
    ) -> ExtractedRequirement | None:
        """Match by stable business identity; never by cross-turn array index."""
        if department:
            for item in extracted:
                if department in item.original_text:
                    return item
        requirement_id = str(normalized.get("requirement_id", ""))
        return next((item for item in extracted if item.draft_id == requirement_id), None)

    @staticmethod
    def _fact_at_stage(
        facts: list[TrackedFact],
        fact_type: FactType,
        department: str,
        stage_turn: int | None,
        *,
        fallback_index: int,
    ) -> TrackedFact | None:
        actor_matches = [
            item
            for item in facts
            if item.fact.fact_type == fact_type
            and department
            and (item.fact.actor or "").strip() == department.strip()
        ]
        candidates = actor_matches or [
            item
            for item in facts
            if item.fact.fact_type == fact_type and item.requirement_index == fallback_index
        ]
        if stage_turn is not None:
            candidates = [item for item in candidates if item.turn_added <= stage_turn]
        else:
            active = [item for item in candidates if item.status.value == "active"]
            candidates = active or candidates
        return max(candidates, key=lambda item: item.turn_added, default=None)

    def _build_history_stages(
        self,
        state: ConversationState,
        snapshots: list[dict[str, Any]],
    ) -> list[ExportHistoryStage]:
        if not snapshots:
            return []
        labeled: list[tuple[str, dict[str, Any], int | None, bool]] = [
            ("Original", snapshots[0], 0, False)
        ]
        for index, snapshot in enumerate(snapshots[1:], start=1):
            stage_turn = snapshot.get("turn_index")
            labeled.append(
                (
                    f"Update {index}",
                    snapshot,
                    stage_turn if isinstance(stage_turn, int) else index,
                    False,
                )
            )
        labeled.append(("Final", snapshots[-1], None, True))

        stages: list[ExportHistoryStage] = []
        for label, snapshot, stage_turn, is_final in labeled:
            comparison = compare_snapshot_dimensions(snapshot)
            conflict_count = comparison.composite_relation_count
            stages.append(
                ExportHistoryStage(
                    label=label,
                    requirements=self._build_requirements(
                        state.requirements,
                        snapshot,
                        state.facts,
                        stage_turn=stage_turn,
                        is_final=is_final,
                    ),
                    time_comparison=_comparison_label(
                        "时间", comparison.time_overlap, comparison.time_overlap_range
                    ),
                    altitude_comparison=_comparison_label(
                        "高度", comparison.altitude_overlap, comparison.altitude_overlap_range
                    ),
                    spatial_comparison=_comparison_label(
                        "空间", comparison.spatial_overlap, comparison.spatial_description
                    ),
                    conflict_count=conflict_count,
                    conflict_status=(
                        f"综合运行冲突已形成（engine relation {conflict_count} 项）"
                        if comparison.composite_conflict
                        else "综合运行冲突未形成（engine relation 0 项）"
                    ),
                )
            )
        return stages

    # ------------------------------------------------------------------
    # Conflicts
    # ------------------------------------------------------------------

    def _build_conflicts(
        self,
        snapshot: dict[str, Any],
        requirements: list[ExportRequirement] | None = None,
        *,
        status: str = "original",
    ) -> list[ExportConflict]:
        """Build conflicts from the analysis snapshot's merged relations."""
        relations: list[dict[str, Any]] = snapshot.get("merged_relations", []) or []
        display_names = {item.requirement_id: item.display_name for item in (requirements or [])}
        comparison = compare_snapshot_dimensions(snapshot)
        conflicts: list[ExportConflict] = []
        for rel in relations:
            rel_type = rel.get("relation_type", "")
            # Skip non-conflict relation types
            if rel_type in ("dependency", "duplicate", "no_relation"):
                continue
            req_ids = rel.get("requirement_ids", []) or []
            if isinstance(req_ids, list):
                req_ids_list = [str(r) for r in req_ids[:2]]
            else:
                req_ids_list = [str(req_ids)]

            overlap = _business_overlap_summary(comparison)
            relation_names = [
                display_names[requirement_id]
                for requirement_id in req_ids_list
                if requirement_id in display_names
            ]
            explanation = _business_conflict_explanation(
                relation_names,
                comparison.time_overlap_range,
                comparison.spatial_description,
                comparison.altitude_overlap_range,
            )

            conflicts.append(
                ExportConflict(
                    conflict_id=rel.get("relation_id", ""),
                    relation_type=rel_type,
                    relation_type_label=_RELATION_LABELS.get(rel_type, "冲突关系"),
                    requirement_ids=req_ids_list,
                    requirement_display_names=relation_names,
                    explanation=explanation,
                    severity=rel.get("severity", ""),
                    severity_label=_SEVERITY_LABELS.get(rel.get("severity", ""), ""),
                    judgment_source=rel.get("judgment_source", ""),
                    judgment_source_label=_JUDGMENT_SOURCE_LABELS.get(
                        rel.get("judgment_source", ""), ""
                    ),
                    overlapping_range=overlap,
                    status=status,
                    status_label=_CONFLICT_STATUS_LABELS.get(status, status),
                    requires_human_review=rel.get("requires_human_review", False),
                )
            )
        return conflicts

    @staticmethod
    def _format_overlap(evidence_vals: dict[str, Any]) -> str:
        """Render ``evidence_values`` as a compact, bounded 重叠范围 string.

        Time-window evidence is stored as nested dicts (``left_window`` /
        ``right_window``) whose raw repr easily exceeds the 256-char field
        limit once requirement ids are UUIDs. Flatten such dicts to their
        non-``None`` values, keep scalar values verbatim, and skip structures
        that are not display-friendly, then cap the result.
        """
        parts: list[str] = []
        for k, v in evidence_vals.items():
            if v is None:
                continue
            if isinstance(v, dict):
                compact = "~".join(str(x) for x in v.values() if x is not None)
                if compact:
                    parts.append(f"{k}={compact}")
            elif isinstance(v, (str, int, float, bool)):
                parts.append(f"{k}={v}")
        return "；".join(parts)[:256]

    def _build_final_conflicts(
        self,
        snapshot: dict[str, Any],
        requirements: list[ExportRequirement],
    ) -> list[ExportConflict]:
        """Determine which conflicts remain after coordination.

        If the final status is COMPLETED and there are no remaining issues,
        returns an empty list. Otherwise returns the same as _build_conflicts
        but with status 'resolved' or 'active'.
        """
        final_status = snapshot.get("final_status", "")
        issues: list[dict[str, Any]] = snapshot.get("issues", []) or []

        if final_status == "completed" and not issues:
            # All conflicts resolved
            conflicts = self._build_conflicts(snapshot, requirements, status="resolved")
            for c in conflicts:
                c.status = "resolved"
                c.status_label = _CONFLICT_STATUS_LABELS["resolved"]
            return conflicts
        return []

    # ------------------------------------------------------------------
    # Coordination actions (from TrackedFact lifecycle)
    # ------------------------------------------------------------------

    def _build_coordination_actions(
        self,
        facts: list[TrackedFact],
        snapshots: list[dict[str, Any]] | None = None,
    ) -> list[ExportCoordinationAction]:
        """Derive coordination actions from fact lifecycle tracking.

        Each UPDATE/REMOVE operation on a fact represents a coordination action.
        We group facts by turn and field type to produce readable action
        descriptions.  A post-update snapshot is used to enrich the result with
        which conflict dimensions actually remain (e.g. "time conflict still
        overlaps" after an altitude-only fix) — read from the persisted engine
        output, never recomputed here.

        For an UPDATE the update turn is the successor fact's ``turn_added``
        (UPDATE does not set ``turn_removed``); REMOVE sets ``turn_removed``.
        """
        if not facts:
            return []

        snapshots = snapshots or []
        # Map turn_index → snapshot so each action can report whether its
        # related conflict dimension was actually resolved (from the snapshot
        # taken right after the update), without re-running any engine.
        snap_by_turn: dict[int, dict[str, Any]] = {}
        for snap in snapshots:
            ti = snap.get("turn_index")
            if isinstance(ti, int):
                snap_by_turn[ti] = snap

        actions: list[ExportCoordinationAction] = []
        # Track the latest active fact per type/requirement to compare
        active_by_key: dict[tuple[str, int], TrackedFact] = {}
        # Track facts that were superseded
        superseded: list[TrackedFact] = []

        for f in sorted(facts, key=lambda x: x.turn_added):
            req_idx = f.requirement_index or 0
            key = (f.fact.fact_type.value, req_idx)

            if f.status.value == "superseded" and f.superseded_by:
                superseded.append(f)
            if f.status.value == "active":
                active_by_key[key] = f

        def _effective_update_turn(f: TrackedFact) -> int:
            nf = active_by_key.get((f.fact.fact_type.value, f.requirement_index or 0))
            return f.turn_removed or (nf.turn_added if nf else f.turn_added)

        # Order actions chronologically by the turn each update took effect
        # (REMOVE: turn_removed; UPDATE: successor fact's turn_added). Superseded
        # facts share the original turn_added, so this is the only stable order.
        superseded.sort(key=_effective_update_turn)

        for i, old_fact in enumerate(superseded):
            req_idx = old_fact.requirement_index or 0
            key = (old_fact.fact.fact_type.value, req_idx)
            new_fact = active_by_key.get(key)

            field_label = _FACT_TYPE_FIELD_LABELS.get(
                old_fact.fact.fact_type.value, old_fact.fact.fact_type.value
            )
            before = self._fact_display_value(old_fact)
            after = self._fact_display_value(new_fact) if new_fact else "（已移除）"
            after = after or "锛堝凡绉婚櫎锛?"
            update_turn = _effective_update_turn(old_fact)

            result_summary = self._coordination_result(
                field_label,
                before,
                after,
                req_idx,
                update_turn,
                snap_by_turn,
                snapshots,
                i,
            )

            actions.append(
                ExportCoordinationAction(
                    turn_index=update_turn,
                    action_description=f"修改{field_label}",
                    field_changed=field_label,
                    before_value=before,
                    after_value=after,
                    result_summary=result_summary,
                )
            )

        return actions

    @staticmethod
    def _fact_display_value(fact: TrackedFact | None) -> str:
        if fact is None:
            return ""
        value = fact.fact.raw_value or ""
        unit = fact.fact.unit or ""
        if not unit or unit in value:
            return value
        suffix_match = re.fullmatch(r"(\d+(?:\.\d+)?)(以下|以内|以上)", value)
        if suffix_match:
            return f"{suffix_match.group(1)}{unit}{suffix_match.group(2)}"
        return f"{value}{unit}"

    @staticmethod
    def _snapshot_at_or_after(
        snap_by_turn: dict[int, dict[str, Any]], update_turn: int
    ) -> dict[str, Any] | None:
        """Return the snapshot for *update_turn*, or the next later one."""
        if update_turn in snap_by_turn:
            return snap_by_turn[update_turn]
        later = sorted(t for t in snap_by_turn if t >= update_turn)
        if later:
            return snap_by_turn[later[0]]
        return None

    @staticmethod
    def _remaining_conflicts_for(snapshot: dict[str, Any], requirement_index: int) -> list[str]:
        """List conflict-dimension labels involving a requirement in a snapshot."""
        relations: list[dict[str, Any]] = snapshot.get("merged_relations", []) or []
        labels: list[str] = []
        for rel in relations:
            rel_type = rel.get("relation_type", "")
            if rel_type in ("dependency", "duplicate", "no_relation"):
                continue
            req_ids = [str(r) for r in (rel.get("requirement_ids", []) or [])]
            if not (str(requirement_index) in req_ids or f"req-{requirement_index}" in req_ids):
                continue
            label = _RELATION_LABELS.get(rel_type, rel_type)
            if label not in labels:
                labels.append(label)
        return labels

    def _coordination_result(
        self,
        field_label: str,
        before: str,
        after: str,
        requirement_index: int,
        update_turn: int,
        snap_by_turn: dict[int, dict[str, Any]],
        snapshots: list[dict[str, Any]],
        action_index: int,
    ) -> str:
        """Describe what the update achieved, based on the post-update snapshot."""
        base = f"{field_label}: {before} → {after}"
        post = self._snapshot_at_or_after(snap_by_turn, update_turn)
        if post is None and action_index + 1 < len(snapshots):
            # No turn-stamped history (legacy state): assume the next snapshot
            # in chronological order reflects this update.
            post = snapshots[action_index + 1]
        if post is None:
            return base
        if snapshots and not self._build_conflicts(snapshots[0]):
            return (
                f"{field_label} 已更新（{before} → {after}）；"
                "engine 原始冲突为0，未形成需要解除的冲突关系"
            )
        remaining = self._remaining_conflicts_for(post, requirement_index)
        if remaining:
            return (
                f"{field_label} 已更新（{before} → {after}）；相关冲突仍存：{'、'.join(remaining)}"
            )
        return f"{field_label} 已更新（{before} → {after}）；相关冲突已解除"

    # ------------------------------------------------------------------
    # Policy evidence
    # ------------------------------------------------------------------

    @staticmethod
    def _build_persisted_evidence(state: ConversationState) -> list[ExportEvidence]:
        result: list[ExportEvidence] = []
        for item in state.adopted_policy_evidence:
            level_by_jurisdiction = {
                "jinan": "市级",
                "shandong": "省级",
                "national": "国家级",
            }
            level = level_by_jurisdiction.get(item.jurisdiction or "", "")
            result.append(
                ExportEvidence(
                    evidence_id=item.evidence_id or item.document_id,
                    document_id=item.document_id,
                    level=level,
                    jurisdiction=item.jurisdiction or "",
                    title=item.title,
                    issuing_authorities=[item.issuer] if item.issuer else [],
                    document_number=item.document_number,
                    page_start=item.page_start,
                    page_end=item.page_end,
                    locator_type="page" if item.page_start else "unavailable",
                    excerpt=item.evidence_summary,
                    support_status=item.support_status,
                    support_status_label=_support_status_label(item.support_status),
                    source_url=str(item.source_url) if item.source_url else None,
                )
            )
        return result

    def _build_evidence(self, snapshots: list[dict[str, Any]]) -> list[ExportEvidence]:
        """Merge adopted policy evidence across every persisted pipeline snapshot.

        Iterates oldest → newest so evidence adopted during earlier analysis
        turns (e.g. Turn 1) still appears in the export even when the FINAL
        snapshot's re-review added nothing new. Dedup by ``evidence_id``,
        first-seen wins. Never triggers a policy search — only reads what was
        already persisted.
        """
        if not snapshots:
            return []

        seen: set[str] = set()
        evidence_list: list[ExportEvidence] = []

        for snapshot in snapshots:
            evidence_review = snapshot.get("evidence_review") or {}
            if not isinstance(evidence_review, dict):
                continue
            findings: list[dict[str, Any]] = evidence_review.get("findings", []) or []
            for finding in findings:
                evidence = self._build_evidence_item(finding)
                if not evidence.evidence_id or evidence.evidence_id in seen:
                    continue
                seen.add(evidence.evidence_id)
                evidence_list.append(evidence)

        return evidence_list

    def _build_evidence_item(self, finding: dict[str, Any]) -> ExportEvidence:
        """Build a single ExportEvidence from one evidence finding dict."""
        locator = finding.get("locator") or {}
        if isinstance(locator, dict):
            page_start = locator.get("page_start")
            page_end = locator.get("page_end")
            locator_type = locator.get("locator_type", "unavailable")
        else:
            page_start = None
            page_end = None
            locator_type = "unavailable"

        # Determine policy level from jurisdiction scope
        jurisdiction_scope = finding.get("jurisdiction_scope") or {}
        level = ""
        if isinstance(jurisdiction_scope, dict):
            city_codes = jurisdiction_scope.get("city_codes", []) or []
            province_codes = jurisdiction_scope.get("province_codes", []) or []
            if city_codes:
                level = "市级"
            elif province_codes:
                level = "省级"
            elif jurisdiction_scope.get("country_code"):
                level = "国家级"
            named = jurisdiction_scope.get("named_regions", []) or []
            if not level and named:
                level = "区域级"

        issuing = finding.get("issuing_authorities", []) or []
        if isinstance(issuing, str):
            issuing = [issuing]

        return ExportEvidence(
            evidence_id=str(finding.get("evidence_id", "")),
            document_id=str(finding.get("document_id", "")),
            level=level,
            jurisdiction=str(finding.get("jurisdiction_id", "") or finding.get("jurisdiction", "")),
            title=str(finding.get("title", "")),
            issuing_authorities=[str(a) for a in issuing],
            document_number=finding.get("document_number"),
            page_start=int(page_start) if page_start is not None else None,
            page_end=int(page_end) if page_end is not None else None,
            locator_type=str(locator_type),
            excerpt=str(finding.get("excerpt", "") or finding.get("detail", ""))[:2000],
            support_status=str(finding.get("evidence_support_status", "unverifiable")),
            support_status_label=_support_status_label(
                str(finding.get("evidence_support_status", "unverifiable"))
            ),
            source_url=(str(finding["source_url"]) if finding.get("source_url") else None),
        )

    # ------------------------------------------------------------------
    # Pending items
    # ------------------------------------------------------------------

    def _build_pending_items(self, state: ConversationState, snapshot: dict[str, Any]) -> list[str]:
        """Read pending items exclusively from persisted ``analysis.issues``."""
        del state  # Explicitly exclude pending_questions and narrative notes.
        items: list[str] = []
        issues: list[dict[str, Any]] = snapshot.get("issues", []) or []
        for issue in issues:
            if isinstance(issue, dict) and issue.get("requires_human_review"):
                expl = issue.get("explanation", "") or issue.get("description", "")
                if expl and expl not in items:
                    items.append(str(expl))
        return items[:20]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_req_num(requirement_id: str) -> int | None:
    """Try to extract a numeric index from a requirement id string."""
    import re

    m = re.search(r"(\d+)$", requirement_id)
    if m:
        return int(m.group(1))
    return None


def _extract_date(text: str) -> str:
    match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    return match.group(1) if match else ""


def _task_type_text(fact: TrackedFact | None, fallback: str) -> str:
    values: list[str] = []
    if fact is not None:
        values.extend([fact.fact.subject or "", fact.fact.raw_value or ""])
    values.append(fallback)
    joined = " ".join(values)
    if "巡查" in joined or "巡检" in joined:
        return "无人机巡查"
    if "配送" in joined or "物流" in joined:
        return "无人机配送"
    return next((value for value in values if value), "")


def _requirement_display_name(department: str, task_type: str) -> str:
    """Build the sole user-visible task identity from business fields."""
    department_text = department.strip()
    task_text = task_type.strip()
    if task_text and not task_text.endswith("任务"):
        task_text = f"{task_text}任务"
    if department_text and task_text.startswith(department_text):
        return task_text
    return f"{department_text}{task_text}" or "未命名任务"


def _business_conflict_explanation(
    display_names: list[str],
    overlap_time: str | None,
    area: str | None,
    altitude: str | None,
) -> str:
    """Render a conflict without internal identifiers or engine role markers."""
    task_text = " 与 ".join(display_names) if display_names else "相关任务"
    details: list[str] = []
    if overlap_time:
        details.append(f"时间窗口：{overlap_time.replace('–', '-')}")
    if area:
        details.append(f"作业空间：{area}")
    if altitude:
        details.append(f"高度区间：{altitude.replace('–', '-').replace('m', '米')}")
    detail_text = "；".join(details)
    if detail_text:
        detail_text += "。"
    return (
        f"{task_text}的{detail_text}"
        "上述运行条件存在重叠，因此形成并发运行冲突。"
        "建议错峰调整、高度分层或调整作业区域。"
    )


def _business_overlap_summary(comparison: Any) -> str:
    """Return only user-facing dimensional evidence for export tables."""
    parts: list[str] = []
    if comparison.time_overlap_range:
        parts.append(f"时间窗口：{comparison.time_overlap_range}")
    if comparison.spatial_description:
        parts.append(f"作业空间：{comparison.spatial_description}")
    if comparison.altitude_overlap_range:
        parts.append(f"高度区间：{comparison.altitude_overlap_range}")
    return "；".join(parts)[:256]


def _support_status_label(status: str) -> str:
    return {
        "applicable": "已验证支持关系",
        "supported": "已验证支持关系",
        "partially_supported": "部分支持关系",
        "unverifiable": "未直接验证支持关系",
        "uncertain": "待人工确认支持关系",
        "not_applicable": "未形成支持关系",
        "unsupported": "未形成支持关系",
    }.get(status.strip().lower(), "待人工确认支持关系")


def _structured_requirement_text(
    *,
    department: str,
    task_type: str,
    date_text: str,
    start_time: str,
    end_time: str,
    area: str,
    altitude_description: str,
    fallback: str,
) -> str:
    parts = [value for value in (department, task_type) if value]
    if date_text or start_time or end_time:
        time_text = " ".join(
            value
            for value in (
                date_text,
                f"{start_time}-{end_time}" if start_time or end_time else "",
            )
            if value
        )
        parts.append(f"执行时间：{time_text}")
    if area:
        parts.append(f"作业区域：{area}")
    if altitude_description:
        parts.append(altitude_description)
    return "；".join(parts) if parts else fallback


def _comparison_label(label: str, overlaps: bool | None, detail: str | None) -> str:
    if overlaps is True:
        return f"{label}有重叠" + (f"（{detail}）" if detail else "")
    if overlaps is False:
        return f"{label}无重叠"
    return f"{label}信息不足"


def _parse_altitude(text: str) -> tuple[float | None, float | None]:
    """Extract min/max altitude in meters from a Chinese altitude description.

    Handles patterns like:
    - "100-130米" → (100.0, 130.0)
    - "≤120m" or "120米以下" → (None, 120.0)
    - "80米以下" → (None, 80.0)
    - "不低于100米" → (100.0, None)
    """
    import re

    # Range: "100-130米" or "100～130m"
    m = re.search(r"(\d+(?:\.\d+)?)\s*[-～~]\s*(\d+(?:\.\d+)?)\s*[米m]", text)
    if m:
        return float(m.group(1)), float(m.group(2))

    # Upper bound: "≤120m", "≤120米", "120米以下", "控制在120米以下", "不超过120米"
    m = re.search(r"[≤<]\s*(\d+(?:\.\d+)?)\s*[米m]", text)
    if m:
        return None, float(m.group(1))

    m = re.search(r"(\d+(?:\.\d+)?)\s*[米m]\s*以[下内]", text)
    if m:
        return None, float(m.group(1))

    m = re.search(r"(?:不超过|控制在|最高)\s*(\d+(?:\.\d+)?)\s*[米m]", text)
    if m:
        return None, float(m.group(1))

    # Lower bound: "不低于100米", "100米以上"
    m = re.search(r"[≥>]\s*(\d+(?:\.\d+)?)\s*[米m]", text)
    if m:
        return float(m.group(1)), None

    m = re.search(r"(\d+(?:\.\d+)?)\s*[米m]\s*以[上外]", text)
    if m:
        return float(m.group(1)), None

    m = re.search(r"(?:不低于|至少)\s*(\d+(?:\.\d+)?)\s*[米m]", text)
    if m:
        return float(m.group(1)), None

    # Exact: "120米" (single value without range indicator)
    m = re.search(r"(?:高度)?\s*(\d+(?:\.\d+)?)\s*[米m](?!\s*以)", text)
    if m:
        val = float(m.group(1))
        return val, val

    return None, None
