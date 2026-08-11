"""Builds ``DeliveryExportData`` from persisted ``ConversationState``.

Pure deterministic rendering — zero model calls, zero policy searches.
Designed to work even when the model provider is unavailable.
"""

from __future__ import annotations

from datetime import datetime

from app.schemas.atomic_fact import FactOperation, FactType, TrackedFact
from app.schemas.conversation_state import ConversationState, ExtractedRequirement
from app.schemas.delivery_export import (
    DeliveryExportData,
    ExportConflict,
    ExportCoordinationAction,
    ExportEvidence,
    ExportRequirement,
)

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
        """Construct the full ``DeliveryExportData`` from *state*."""
        snapshot = state.last_analysis_snapshot or {}
        now = datetime.now()

        # --- Requirements ---
        requirements = self._build_requirements(state.requirements, snapshot)

        # --- Conflicts ---
        original_conflicts = self._build_conflicts(snapshot, status="original")
        final_conflicts = self._build_final_conflicts(snapshot)

        # --- Coordination actions (from TrackedFact lifecycle) ---
        coordination_actions = self._build_coordination_actions(state.facts)

        # --- Policy evidence ---
        policy_evidence = self._build_evidence(snapshot)

        # --- Pending items ---
        pending_items = self._build_pending_items(state, snapshot)

        # --- Analysis status ---
        final_status = snapshot.get("final_status", "unknown")
        if isinstance(final_status, str):
            analysis_status = final_status
        else:
            analysis_status = "unknown"

        return DeliveryExportData(
            project_title="济南市低空跨部门任务协同分析报告",
            conversation_id=state.conversation_id,
            generated_at=now,
            jurisdiction=state.primary_jurisdiction,
            requirements=requirements,
            original_conflicts=original_conflicts,
            final_conflicts=final_conflicts,
            coordination_actions=coordination_actions,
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
    # Requirements
    # ------------------------------------------------------------------

    def _build_requirements(
        self,
        extracted: list[ExtractedRequirement],
        snapshot: dict,
    ) -> list[ExportRequirement]:
        """Build export requirements from extracted requirements + normalized data."""
        normalized_list: list[dict] = snapshot.get("normalized_requirements", []) or []
        normalized_by_id: dict[int, dict] = {}
        for nr in normalized_list:
            idx = nr.get("index", -1) if "index" in nr else -1
            # Map by position — normalized requirements are ordered
            rid = nr.get("requirement_id", "")
            rid_num = _parse_req_num(rid)
            if rid_num is not None:
                normalized_by_id[rid_num] = nr

        requirements: list[ExportRequirement] = []
        for i, ext in enumerate(extracted):
            nr = normalized_by_id.get(i, {})
            if not nr and i < len(normalized_list):
                nr = normalized_list[i]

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
            raw_text = nr.get("raw_text", "") or ext.original_text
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

            department = nr.get("department", "") or ""
            if isinstance(department, dict):
                department = department.get("value", "")
            task_type = nr.get("scenario_type", "") or ""

            # Determine if this is the final version
            is_final = snapshot.get("final_status") == "completed" or False

            requirements.append(
                ExportRequirement(
                    index=i,
                    requirement_id=nr.get("requirement_id", f"req-{i}"),
                    department=str(department),
                    task_type=str(task_type),
                    area=area,
                    date_text=date_text,
                    start_time=start_time,
                    end_time=end_time,
                    min_altitude_m=min_alt,
                    max_altitude_m=max_alt,
                    altitude_description=alt_desc,
                    original_text=ext.original_text[:4000],
                    status="final" if is_final else "active",
                    is_final=is_final,
                )
            )
        return requirements

    # ------------------------------------------------------------------
    # Conflicts
    # ------------------------------------------------------------------

    def _build_conflicts(
        self, snapshot: dict, *, status: str = "original"
    ) -> list[ExportConflict]:
        """Build conflicts from the analysis snapshot's merged relations."""
        relations: list[dict] = snapshot.get("merged_relations", []) or []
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

            evidence_vals = rel.get("evidence_values", {}) or {}
            overlap = ""
            if isinstance(evidence_vals, dict):
                parts = []
                for k, v in evidence_vals.items():
                    parts.append(f"{k}={v}")
                overlap = "；".join(parts)

            conflicts.append(
                ExportConflict(
                    conflict_id=rel.get("relation_id", ""),
                    relation_type=rel_type,
                    requirement_ids=req_ids_list,
                    explanation=rel.get("explanation", ""),
                    severity=rel.get("severity", ""),
                    judgment_source=rel.get("judgment_source", ""),
                    overlapping_range=overlap,
                    status=status,
                    requires_human_review=rel.get("requires_human_review", False),
                )
            )
        return conflicts

    def _build_final_conflicts(self, snapshot: dict) -> list[ExportConflict]:
        """Determine which conflicts remain after coordination.

        If the final status is COMPLETED and there are no remaining issues,
        returns an empty list. Otherwise returns the same as _build_conflicts
        but with status 'resolved' or 'active'.
        """
        relations: list[dict] = snapshot.get("merged_relations", []) or []
        final_status = snapshot.get("final_status", "")
        issues: list[dict] = snapshot.get("issues", []) or []

        if final_status == "completed" and not issues:
            # All conflicts resolved
            conflicts = self._build_conflicts(snapshot, status="resolved")
            for c in conflicts:
                c.status = "resolved"
            return conflicts
        return []

    # ------------------------------------------------------------------
    # Coordination actions (from TrackedFact lifecycle)
    # ------------------------------------------------------------------

    def _build_coordination_actions(
        self, facts: list[TrackedFact]
    ) -> list[ExportCoordinationAction]:
        """Derive coordination actions from fact lifecycle tracking.

        Each UPDATE/REMOVE operation on a fact represents a coordination action.
        We group facts by turn and field type to produce readable action descriptions.
        """
        if not facts:
            return []

        # Find facts that were updated or removed (indicating a modification)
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

        for old_fact in superseded:
            req_idx = old_fact.requirement_index or 0
            key = (old_fact.fact.fact_type.value, req_idx)
            new_fact = active_by_key.get(key)

            field_label = _FACT_TYPE_FIELD_LABELS.get(
                old_fact.fact.fact_type.value, old_fact.fact.fact_type.value
            )
            before = old_fact.fact.raw_value or ""
            after = new_fact.fact.raw_value if new_fact else "（已移除）"

            actions.append(
                ExportCoordinationAction(
                    turn_index=old_fact.turn_removed or old_fact.turn_added,
                    action_description=f"修改{field_label}",
                    field_changed=field_label,
                    before_value=before,
                    after_value=after,
                    result_summary=f"{field_label}: {before} → {after}",
                )
            )

        return actions

    # ------------------------------------------------------------------
    # Policy evidence
    # ------------------------------------------------------------------

    def _build_evidence(self, snapshot: dict) -> list[ExportEvidence]:
        """Build export evidence from the evidence review in the snapshot."""
        evidence_review = snapshot.get("evidence_review") or {}
        if not isinstance(evidence_review, dict):
            return []

        findings: list[dict] = evidence_review.get("findings", []) or []
        evidence_list: list[ExportEvidence] = []

        for finding in findings:
            if not isinstance(finding, dict):
                continue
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

            evidence_list.append(
                ExportEvidence(
                    evidence_id=str(finding.get("evidence_id", "")),
                    document_id=str(finding.get("document_id", "")),
                    level=level,
                    jurisdiction=str(
                        finding.get("jurisdiction_id", "")
                        or finding.get("jurisdiction", "")
                    ),
                    title=str(finding.get("title", "")),
                    issuing_authorities=[str(a) for a in issuing],
                    document_number=finding.get("document_number"),
                    page_start=int(page_start) if page_start is not None else None,
                    page_end=int(page_end) if page_end is not None else None,
                    locator_type=str(locator_type),
                    excerpt=str(finding.get("excerpt", "") or finding.get("detail", "")),
                    support_status=str(finding.get("evidence_support_status", "unverifiable")),
                    source_url=str(finding.get("source_url", "")) or None,
                )
            )

        return evidence_list

    # ------------------------------------------------------------------
    # Pending items
    # ------------------------------------------------------------------

    def _build_pending_items(
        self, state: ConversationState, snapshot: dict
    ) -> list[str]:
        """Collect pending / uncertain items from state and snapshot."""
        items: list[str] = list(state.pending_questions)

        # Add issues that need human review
        issues: list[dict] = snapshot.get("issues", []) or []
        for issue in issues:
            if isinstance(issue, dict) and issue.get("requires_human_review"):
                expl = issue.get("explanation", "")
                if expl and expl not in items:
                    items.append(str(expl))

        # Add notes from snapshot
        notes: list[str] = snapshot.get("notes", []) or []
        for note in notes:
            if note and note not in items:
                items.append(str(note))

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
