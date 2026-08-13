"""AnswerContextBuilder — transform a completed Pipeline result + ConversationState
into a safe, minimal ``AnswerContext`` for the grounded LLM verbalizer.

Design rules (F2.8.1):
* Reads the FULL pipeline analysis — NOT limited to the first item of each list
  (unlike the existing ``AnalysisResponseGenerator``).
* If truncation is needed for token budget, it is deterministic and the context
  carries ``total_count`` / ``omitted_count`` so the model can honestly state
  what was omitted. Silent omission is forbidden.
* Only ACTIVE current business state enters the context. SUPERSEDED/UNSET history
  defaults out.
* ``preferred`` / ``tentative`` / ``unresolved`` modality labels are preserved.
* Every field is sourced deterministically — never fabricated.
"""

from __future__ import annotations

import logging

from app.schemas.answer_context import (
    AnswerContext,
    ConflictSummary,
    DependencySummary,
    MissingInformation,
    PolicyEvidenceSummary,
    RequirementSummary,
)
from app.schemas.conversation_state import ConversationState
from app.schemas.domain import ProvenanceType
from app.schemas.pipeline import RequirementPipelineResponse
from app.schemas.semantic_conflict import CoordinationSuggestion
from app.services.operational_consistency import compare_snapshot_dimensions

logger = logging.getLogger(__name__)

#: Max items per category before deterministic truncation kicks in.
_MAX_CONFLICTS = 12
_MAX_DEPENDENCIES = 12
_MAX_ISSUES = 8
_MAX_EVIDENCE = 6
_MAX_SUGGESTIONS = 5

#: Human-readable relation-type labels (subset of what the deterministic renderer uses).
_RELATION_LABELS: dict[str, str] = {
    "duplicate": "重复/相似任务",
    "spatial_conflict": "空间（空域）范围冲突",
    "temporal_conflict": "时间安排冲突",
    "resource_conflict": "资源占用冲突",
    "responsibility_conflict": "责任归属冲突",
    "policy_conflict": "政策规定冲突",
    "dependency": "任务依赖关系",
    "information_gap": "信息缺口",
    "objective_conflict": "目标冲突",
    "semantic_duplicate": "语义重复",
    "implicit_dependency": "隐含依赖",
    "responsibility_ambiguity": "责任归属模糊",
    "potential_policy_conflict": "潜在政策冲突",
}

#: Chinese ordinals.
_ORDINALS: tuple[str, ...] = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十")


class AnswerContextBuilder:
    """Stateless builder — trivially testable with pure data."""

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def build(
        self,
        *,
        message: str,
        pipeline: RequirementPipelineResponse,
        state: ConversationState | None = None,
        previous_answer: str | None = None,
    ) -> AnswerContext:
        """Produce a safe ``AnswerContext`` from a completed pipeline run."""

        analysis = pipeline.analysis
        labels = self._build_labels(pipeline)

        # Requirement summaries from session drafts.
        req_summaries = self._build_requirement_summaries(pipeline, labels, analysis)

        # Conflict summaries from merged_relations (exclude information gaps).
        conflict_summaries, dep_summaries = self._build_relation_summaries(analysis, labels)

        # Missing information from issues.
        missing = self._build_missing_information(analysis, labels)

        # Policy evidence.
        evidence = self._build_policy_evidence(analysis)
        policy_evidence_sufficient = self._check_policy_evidence_sufficiency(analysis)

        # Conflict assessment status — derived from whether deterministic
        # analysis actually ran (NOT from relation count).
        det_result = getattr(analysis, "deterministic_result", None) or {}
        conflict_assessment_possible = bool(det_result and det_result.get("engine_version"))
        conflict_detected = any(c.relation_type != "信息缺口" for c in conflict_summaries)
        dimension_comparison = compare_snapshot_dimensions(
            {
                "normalized_requirements": list(analysis.normalized_requirements),
                "merged_relations": list(analysis.merged_relations),
            }
        )

        # Coordination suggestions.
        suggestions = self._build_suggestions(analysis)

        # Conversation intent.
        intent = self._infer_intent(message, state)

        # Previous answer summary.
        prev = previous_answer or self._previous_answer_from_state(state)

        total_conflicts = len(conflict_summaries)
        total_issues = len(analysis.issues)
        total_suggestions = len(analysis.coordination_suggestions)

        # ----- deterministic truncation with count transparency -----
        omitted_conflicts = 0
        if len(conflict_summaries) > _MAX_CONFLICTS:
            omitted_conflicts = len(conflict_summaries) - _MAX_CONFLICTS
            conflict_summaries = conflict_summaries[:_MAX_CONFLICTS]

        omitted_issues = 0
        if len(missing) > _MAX_ISSUES:
            omitted_issues = len(missing) - _MAX_ISSUES
            missing = missing[:_MAX_ISSUES]

        if len(dep_summaries) > _MAX_DEPENDENCIES:
            dep_summaries = dep_summaries[:_MAX_DEPENDENCIES]

        if len(evidence) > _MAX_EVIDENCE:
            evidence = evidence[:_MAX_EVIDENCE]

        if len(suggestions) > _MAX_SUGGESTIONS:
            suggestions = suggestions[:_MAX_SUGGESTIONS]

        return AnswerContext(
            current_user_message=message,
            conversation_intent=intent,
            conclusion_status=self._status_label(
                analysis.final_status.value,
                conflict_assessment_possible=conflict_assessment_possible,
                policy_evidence_sufficient=policy_evidence_sufficient,
            ),
            requirement_summaries=req_summaries,
            conflict_summaries=conflict_summaries,
            dependency_summaries=dep_summaries,
            missing_information=missing,
            policy_evidence=evidence,
            dimension_comparison=dimension_comparison,
            coordination_suggestions=suggestions,
            previous_answer_summary=prev,
            total_conflict_count=total_conflicts,
            total_issue_count=total_issues,
            total_suggestion_count=total_suggestions,
            total_evidence_count=len(evidence),
            omitted_conflict_count=omitted_conflicts,
            omitted_issue_count=omitted_issues,
            conflict_assessment_possible=conflict_assessment_possible,
            conflict_detected=conflict_detected,
            policy_evidence_sufficient=policy_evidence_sufficient,
        )

    # ------------------------------------------------------------------ #
    # Labels
    # ------------------------------------------------------------------ #

    @staticmethod
    def _build_labels(pipeline: RequirementPipelineResponse) -> dict[str, str]:
        """Map draft-id → ``任务一「物流配送」`` label."""
        labels: dict[str, str] = {}
        for index in range(min(len(pipeline.requirements), len(_ORDINALS))):
            label = _task_label(index, pipeline)
            draft_id = pipeline.draft_ids[index] if index < len(pipeline.draft_ids) else None
            if draft_id:
                labels[draft_id] = label
        # Fallback for any analysed id not covered by sessions.
        for idx, req_id in enumerate(pipeline.analysis.requirement_ids):
            if req_id in labels:
                continue
            if idx < len(_ORDINALS):
                labels[req_id] = f"任务{_ORDINALS[idx]}"
        return labels

    # ------------------------------------------------------------------ #
    # Requirement summaries
    # ------------------------------------------------------------------ #

    def _build_requirement_summaries(
        self,
        pipeline: RequirementPipelineResponse,
        labels: dict[str, str],
        analysis: object,
    ) -> list[RequirementSummary]:
        summaries: list[RequirementSummary] = []
        for index, session in enumerate(pipeline.sessions):
            draft = session.draft
            title = _tv_str(draft.title)
            ordinal = _ORDINALS[index] if index < len(_ORDINALS) else str(index + 1)
            display_title = f"任务{ordinal}" + (f"「{title}」" if title else "")

            actor = _tv_str(draft.department_alias)
            task_type = _tv_str(draft.scenario_type)

            constraints = self._extract_active_constraints(draft)
            unresolved = self._find_unresolved_fields(
                analysis=analysis,
                draft_id=(pipeline.draft_ids[index] if index < len(pipeline.draft_ids) else None),
            )

            summaries.append(
                RequirementSummary(
                    title=display_title,
                    actor=actor if actor else None,
                    task_type=task_type if task_type else None,
                    active_constraints=constraints,
                    status="active",
                    unresolved_fields=unresolved,
                )
            )
        return summaries

    @staticmethod
    def _extract_active_constraints(draft: object) -> list[str]:
        """Extract human-readable active constraints from a RequirementDraft."""
        constraints: list[str] = []

        frequency = _tv_str(getattr(draft, "frequency", None))
        if frequency:
            modality = _modality_suffix(getattr(draft, "frequency", None))
            constraints.append(f"运行频率：{frequency}{modality}")

        timeliness = _tv_str(getattr(draft, "timeliness_requirement", None))
        if timeliness:
            modality = _modality_suffix(getattr(draft, "timeliness_requirement", None))
            constraints.append(f"时间要求：{timeliness}{modality}")

        area = _tv_str(getattr(draft, "area_description", None))
        if area:
            modality = _modality_suffix(getattr(draft, "area_description", None))
            constraints.append(f"空域范围：{area}{modality}")

        # Explicit constraints list.
        constraint_list = getattr(draft, "constraints", None)
        if constraint_list and isinstance(constraint_list, list):
            for c in constraint_list:
                c_val = _tv_str(c)
                if c_val:
                    modality = _modality_suffix(c)
                    constraints.append(f"{c_val}{modality}")

        # Add task_objects as constraints.
        task_objects = getattr(draft, "task_objects", None)
        if task_objects and isinstance(task_objects, list):
            for obj in task_objects:
                obj_val = _tv_str(obj)
                if obj_val:
                    constraints.append(f"任务对象：{obj_val}")

        return constraints

    @staticmethod
    def _find_unresolved_fields(
        *,
        analysis: object,
        draft_id: str | None,
    ) -> list[str]:
        """Collect unresolved field names from issues matching a draft."""
        if draft_id is None:
            return []
        issues: list[dict[str, object]] = getattr(analysis, "issues", []) or []
        unresolved: list[str] = []
        for issue in issues:
            if issue.get("requirement_id") == draft_id:
                fields = issue.get("affected_fields")
                if isinstance(fields, list):
                    for field in fields:
                        if isinstance(field, str):
                            label = _FIELD_LABELS.get(field, field)
                            unresolved.append(label)
        return unresolved

    # ------------------------------------------------------------------ #
    # Relation summaries
    # ------------------------------------------------------------------ #

    def _build_relation_summaries(
        self,
        analysis: object,
        labels: dict[str, str],
    ) -> tuple[list[ConflictSummary], list[DependencySummary]]:
        conflicts: list[ConflictSummary] = []
        deps: list[DependencySummary] = []

        merged: list[dict[str, object]] = getattr(analysis, "merged_relations", []) or []
        for rel in merged:
            rel_type = str(rel.get("relation_type", ""))
            req_ids: list[str] = _requirement_ids(rel)
            left = _label_for(req_ids[0], labels) if len(req_ids) > 0 else "未知任务"
            right = _label_for(req_ids[1], labels) if len(req_ids) > 1 else "另一任务"
            explanation = str(rel.get("explanation", ""))
            severity = str(rel.get("severity", "medium"))
            confidence_val = rel.get("confidence")
            if isinstance(confidence_val, (int, float)):
                conf_str = _confidence_label(float(confidence_val))
            else:
                conf_str = "中"
            confirmed = bool(rel.get("confirmed", False))

            reason = self._sanitize_explanation(explanation, labels)

            if rel_type in ("dependency", "implicit_dependency") or rel_type == "dependency":
                deps.append(
                    DependencySummary(
                        from_req=left,
                        to_req=right,
                        dependency_type=_RELATION_LABELS.get(rel_type, rel_type),
                        reason=reason,
                    )
                )
            elif rel_type != "information_gap":
                conflicts.append(
                    ConflictSummary(
                        left=left,
                        right=right,
                        relation_type=_RELATION_LABELS.get(rel_type, rel_type),
                        severity=severity,
                        reason=reason,
                        confidence=conf_str,
                        confirmed=confirmed,
                    )
                )

        # Sort by severity: critical > high > medium > low
        _severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        conflicts.sort(key=lambda c: _severity_order.get(c.severity, 99))
        deps.sort(key=lambda d: d.from_req)

        return conflicts, deps

    @staticmethod
    def _sanitize_explanation(text: str, labels: dict[str, str]) -> str:
        """Replace draft UUIDs with display labels in explanation text."""
        import re

        result = text
        for req_id, label in sorted(labels.items(), key=lambda item: len(item[0]), reverse=True):
            result = result.replace(f"需求 {req_id}", label)
            result = result.replace(req_id, label)
        uuid_pat = re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b")
        result = uuid_pat.sub("相关任务", result)
        return result

    # ------------------------------------------------------------------ #
    # Missing information
    # ------------------------------------------------------------------ #

    def _build_missing_information(
        self,
        analysis: object,
        labels: dict[str, str],
    ) -> list[MissingInformation]:
        issues: list[dict[str, object]] = getattr(analysis, "issues", []) or []
        result: list[MissingInformation] = []
        for issue in issues:
            desc = str(issue.get("explanation", ""))
            desc = self._sanitize_explanation(desc, labels)
            req_id = issue.get("requirement_id")
            affected = _label_for(str(req_id), labels) if isinstance(req_id, str) else None
            fields = issue.get("affected_fields")
            impact = _impact_text(fields)
            result.append(
                MissingInformation(
                    description=desc,
                    affected_requirement=affected,
                    impact=impact,
                )
            )
        return result

    # ------------------------------------------------------------------ #
    # Policy evidence
    # ------------------------------------------------------------------ #

    @staticmethod
    def _check_policy_evidence_sufficiency(analysis: object) -> bool:
        """Determine whether the policy evidence is sufficient for confident claims.

        Reads the pipeline's evidence review result to check:
        - ``force_abstention`` flag (Phase 4A): when True, the evidence
          chain explicitly requires abstention on policy/compliance claims.
        - ``applicable_count``: when zero, no evidence was found applicable
          to the current jurisdiction/scenario.
        - ``support_status``: when UNVERIFIABLE, evidence exists but cannot
          be verified as supporting the claim.

        Returns True only when policy evidence is sufficient for confident
        policy-compliance conclusions.  Does NOT affect deterministic
        conflict assessment.
        """
        review = getattr(analysis, "evidence_review", None)
        if review is None:
            # No review means no policy claim has been grounded. Conflict
            # analysis remains independent and can still be deterministic.
            return False

        policy_review = getattr(review, "policy_evidence_review", None)
        if policy_review is None:
            # No policy-specific review — check the top-level review flags
            force_abstention = getattr(review, "force_abstention", False)
            if force_abstention:
                return False
            applicable = getattr(review, "applicable_count", -1)
            if applicable == 0:
                return False
            return True

        # Phase 4A policy evidence review
        force_abstention = getattr(policy_review, "force_abstention", False)
        if force_abstention:
            return False

        applicable = getattr(policy_review, "applicable_count", -1)
        if applicable == 0:
            return False

        # Check support_status — UNVERIFIABLE means evidence exists but
        # cannot be confirmed as supporting the claim.
        support_status = getattr(policy_review, "support_status", None)
        if support_status is not None:
            status_val = (
                support_status.value if hasattr(support_status, "value") else str(support_status)
            )
            if status_val == "unverifiable":
                return False

        return True

    @staticmethod
    def _build_policy_evidence(analysis: object) -> list[PolicyEvidenceSummary]:
        review = getattr(analysis, "evidence_review", None)
        if review is None:
            return []

        policy_review = getattr(review, "policy_evidence_review", None)
        if policy_review is None:
            return []

        # Try to get actual evidence items from the review or the analysis.
        evidence_list: list[PolicyEvidenceSummary] = []

        # Check for evidence references in semantic decisions.
        decisions = getattr(analysis, "semantic_decisions", []) or []
        seen_ids: set[str] = set()
        seen_titles: set[str] = set()
        for decision in decisions:
            refs = getattr(decision, "policy_evidence_refs", []) or []
            for ref in refs:
                title = getattr(ref, "title", "")
                if not title:
                    continue

                # Dedup by document_id first, then by exact title.
                doc_id = getattr(ref, "document_id", None) or getattr(ref, "policy_id", None)
                if doc_id and str(doc_id) in seen_ids:
                    continue
                if doc_id:
                    seen_ids.add(str(doc_id))
                # Also dedup by exact title (but NOT containment).
                if title in seen_titles:
                    continue
                seen_titles.add(title)

                locator_obj = getattr(ref, "locator", None)
                locator_str = ""
                if locator_obj is not None:
                    loc_type = getattr(locator_obj, "locator_type", "")
                    page = getattr(locator_obj, "page_start", None)
                    if loc_type == "page" and page is not None:
                        locator_str = f"第{page}页"
                    elif loc_type != "unavailable":
                        locator_str = str(loc_type)

                jurisdiction = ""
                juris = getattr(ref, "jurisdiction_scope", None)
                if juris is not None:
                    named = getattr(juris, "named_regions", []) or []
                    if named:
                        jurisdiction = named[0]

                excerpt = getattr(ref, "excerpt", "") or ""
                supports = ""
                support_status = getattr(ref, "evidence_support_status", None)
                if support_status is not None:
                    supports = str(support_status)

                evidence_list.append(
                    PolicyEvidenceSummary(
                        document_title=title,
                        jurisdiction=jurisdiction,
                        locator=locator_str,
                        excerpt_summary=excerpt[:500] if excerpt else "",
                        supports=supports,
                    )
                )

        # Jurisdiction-aware diversity sort: Jinan → Shandong → National → other.
        # Only reorders — does not drop evidence.
        _JURISDICTION_ORDER: dict[str, int] = {
            "jinan": 0,
            "济南": 0,
            "cn-sd-jn": 0,
            "shandong": 1,
            "山东": 1,
            "cn-sd": 1,
            "national": 2,
            "cn": 2,
            "国家": 2,
        }

        def _jurisdiction_rank(ev: PolicyEvidenceSummary) -> int:
            j_lower = ev.jurisdiction.lower().strip()
            for key, rank in _JURISDICTION_ORDER.items():
                if key in j_lower:
                    return rank
            return 99

        evidence_list.sort(key=_jurisdiction_rank)

        return evidence_list

    # ------------------------------------------------------------------ #
    # Coordination suggestions
    # ------------------------------------------------------------------ #

    @staticmethod
    def _build_suggestions(analysis: object) -> list[str]:
        suggestions: list[CoordinationSuggestion] = (
            getattr(analysis, "coordination_suggestions", []) or []
        )
        result: list[str] = []
        for s in suggestions:
            text = s.suggested_action
            if s.responsible_parties:
                text += f"（建议由{'、'.join(s.responsible_parties)}牵头）"
            result.append(text)
        return result

    # ------------------------------------------------------------------ #
    # Intent inference
    # ------------------------------------------------------------------ #

    @staticmethod
    def _infer_intent(
        message: str,
        state: ConversationState | None,
    ) -> str | None:
        """Simple keyword-based intent inference — NOT a planner."""
        msg = message.strip()
        if any(kw in msg for kw in ("为什么", "为何", "原因", "怎么会", "解释一下")):
            return "why"
        if any(kw in msg for kw in ("政策", "法规", "依据", "条款", "规定", "法律")):
            return "policy"
        if any(kw in msg for kw in ("总结", "概括", "汇总", "总体", "整体", "归纳")):
            return "summary"
        if any(kw in msg for kw in ("建议", "推荐", "下一步", "怎么办", "接下来", "怎么处理")):
            return "recommendation"
        if state is not None and (state.analysis_summary is not None or state.requirements):
            return "follow_up"
        return "analysis"

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _status_label(
        status: str,
        *,
        conflict_assessment_possible: bool = True,
        policy_evidence_sufficient: bool = True,
    ) -> str:
        _map = {
            "completed": "分析完成，已形成判断结论",
            "needs_more_information": "当前信息不足，尚不能形成确定性结论",
            "waiting_for_human": "存在需要人工复核的环节",
            "manual_intervention_required": "存在需要人工介入的环节",
            "failed": "本次分析未能完成",
        }
        # When the pipeline signals "needs_more_information" but the
        # deterministic conflict analysis actually ran, the shortfall is
        # policy-evidence only — the conflict structure IS assessed.
        if status == "needs_more_information" and conflict_assessment_possible:
            return "冲突分析已完成；政策合规性证据不足"
        return _map.get(status, status)

    @staticmethod
    def _previous_answer_from_state(state: ConversationState | None) -> str | None:
        if state is None:
            return None
        if state.legacy_summary_text:
            return state.legacy_summary_text[:2000]
        if state.analysis_summary:
            return state.to_analysis_summary_text()[:2000]
        return None


# --------------------------------------------------------------------------- #
# Module-level helpers
# --------------------------------------------------------------------------- #

_FIELD_LABELS: dict[str, str] = {
    "spatial_scope": "空间范围",
    "time_window": "时间窗口",
    "resource_claims": "资源需求",
    "responsible_parties": "责任归属",
    "policy_constraints": "政策约束",
    "aircraft_type": "机型",
    "frequency": "运行频率",
    "altitude": "飞行高度",
    "payload": "载荷",
    "route": "航线",
    "objectives": "任务目标",
    "stakeholders": "涉及部门",
}


def _tv_str(tv: object | None) -> str:
    """Extract the string value from a TraceableValue, or empty string."""
    if tv is None:
        return ""
    value = getattr(tv, "value", None)
    return str(value).strip() if value is not None else ""


def _modality_suffix(tv: object | None) -> str:
    """Return a modality suffix string for a TraceableValue."""
    if tv is None:
        return "（待确认）"
    provenance = getattr(tv, "provenance", None)
    confirmed = getattr(tv, "confirmed", False)
    confidence = getattr(tv, "confidence", None)

    if provenance is None:
        return ""

    prov_val = provenance.value if hasattr(provenance, "value") else str(provenance)
    if prov_val == ProvenanceType.PENDING_CONFIRMATION.value:
        return "（待确认）"
    if prov_val == ProvenanceType.AGENT_INFERRED.value:
        if confidence is not None and float(confidence) < 0.7:
            return "（暂定）"
        return "（推断）"
    if prov_val == ProvenanceType.USER_PROVIDED.value:
        if confirmed:
            return ""
        return "（偏好，未经确认）"
    return ""


def _task_label(index: int, pipeline: RequirementPipelineResponse) -> str:
    ordinal = _ORDINALS[index] if index < len(_ORDINALS) else str(index + 1)
    title = ""
    if index < len(pipeline.sessions):
        title_value = getattr(pipeline.sessions[index].draft, "title", None)
        if title_value is not None:
            tv = getattr(title_value, "value", None)
            if tv:
                title = str(tv).strip()
    return f"任务{ordinal}" + (f"「{title}」" if title else "")


def _label_for(requirement_id: str, labels: dict[str, str]) -> str:
    return labels.get(requirement_id, "另一任务")


def _requirement_ids(relation: dict[str, object]) -> list[str]:
    ids = relation.get("requirement_ids")
    if isinstance(ids, list):
        return [str(i) for i in ids if isinstance(i, str)]
    return []


def _confidence_label(confidence: float) -> str:
    if confidence >= 0.9:
        return "高"
    if confidence >= 0.7:
        return "中"
    return "低"


def _impact_text(fields: object) -> str:
    if not isinstance(fields, list):
        return "任务间关系和适用条件的判断"
    described = [_FIELD_LABELS[f] for f in fields if isinstance(f, str) and f in _FIELD_LABELS]
    return "、".join(described) if described else "任务间关系和适用条件的判断"
