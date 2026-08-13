"""Server-side session store for the multi-turn conversation agent.

Wraps the repository and adds domain logic for building state from a
completed turn and hydrating it for a follow-up turn.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.repositories.conversation_state import ConversationStateRepository
from app.schemas.agent_chat import AgentChatTurnResponse
from app.schemas.atomic_fact import CoverageReport, TrackedFact
from app.schemas.conversation_state import (
    AnalysisResultSummary,
    ConversationState,
    EvidenceSummary,
    ExtractedRequirement,
    PersistedPolicyEvidence,
)
from app.schemas.pipeline import RequirementPipelineResponse


class ConversationStateStore:
    """Reads/writes per-conversation agent session state via SQLite."""

    def __init__(self, repository: ConversationStateRepository) -> None:
        self._repo = repository

    async def load(self, conversation_id: str) -> ConversationState | None:
        """Restore the state for an existing conversation, or None."""
        return await self._repo.get(conversation_id)

    async def save_from_turn(
        self,
        conversation_id: str,
        turn_index: int,
        message: str,
        response: AgentChatTurnResponse,
        *,
        tracked_facts: list[TrackedFact] | None = None,
        adopted_policy_evidence: list[PersistedPolicyEvidence] | None = None,
    ) -> ConversationState:
        """Build and persist a ``ConversationState`` from a completed turn.

        F2.9 — non-pipeline turns (``search_policy`` / ``answer`` / ``clarify``)
        carry no new requirements, so the previously accumulated requirement
        state (structured requirements, summary, evidence, pending questions) is
        preserved instead of being overwritten with empty values.

        F2.9.3c — ``tracked_facts`` is passed explicitly from the resolver
        (not via the public pipeline response).  ``None`` means "do not update
        facts" (preserve prior state); ``[]`` means "this turn explicitly
        produced zero facts" (rare — would trigger the fail-fast invariant
        in the caller).
        """
        now = datetime.now(UTC)
        prior = await self._repo.get(conversation_id)

        requirements = self._extract_requirements(response.pipeline)
        analysis_summary = self._build_analysis_summary(response.pipeline)
        evidence = self._build_evidence_summary(response.pipeline)
        legacy_text = self._build_legacy_text(response)
        pending_questions = self._extract_pending_questions(response.pipeline)
        coverage_report = self._extract_coverage_report(response.pipeline)
        adopted_evidence = list(adopted_policy_evidence or [])

        # Resolve primary jurisdiction from the current message (or carry
        # forward from prior state).  This ensures follow-up turns that omit
        # explicit location hints still resolve the correct jurisdiction.
        primary_jurisdiction = _extract_jurisdiction_from_text(message)
        if primary_jurisdiction is None and prior is not None:
            primary_jurisdiction = prior.primary_jurisdiction

        # Build analysis snapshot for export rendering (no model calls needed).
        analysis_snapshot = self._build_analysis_snapshot(
            response.pipeline, prior, turn_index=turn_index
        )
        snapshot_history = self._build_snapshot_history(response.pipeline, prior, analysis_snapshot)

        if response.pipeline is None and prior is not None:
            requirements = requirements or prior.requirements
            analysis_summary = analysis_summary or prior.analysis_summary
            evidence = evidence or prior.evidence
            pending_questions = pending_questions or prior.pending_questions
            legacy_text = legacy_text or prior.legacy_summary_text
            coverage_report = coverage_report or prior.last_coverage_report
            analysis_snapshot = analysis_snapshot or prior.last_analysis_snapshot
            snapshot_history = snapshot_history or (
                [prior.last_analysis_snapshot] if prior.last_analysis_snapshot else []
            )
            # F2.9.3c: non-pipeline turns preserve prior facts — never wipe them.
            if tracked_facts is None:
                tracked_facts = prior.facts if prior.facts else None
            if not adopted_evidence:
                adopted_evidence = list(prior.adopted_policy_evidence)

        # F2.9.3c: None = "do not update facts" → preserve prior.
        # [] = "explicitly empty" (should not happen for analyze/reanalyze).
        if tracked_facts is None and prior is not None:
            tracked_facts = prior.facts if prior.facts else None

        state = ConversationState(
            conversation_id=conversation_id,
            turn_index=turn_index,
            last_action=response.action,
            original_message=message,
            requirements=requirements,
            facts=tracked_facts if tracked_facts is not None else [],
            analysis_summary=analysis_summary,
            evidence=evidence,
            adopted_policy_evidence=adopted_evidence,
            legacy_summary_text=legacy_text,
            pending_questions=pending_questions,
            last_coverage_report=coverage_report,
            primary_jurisdiction=primary_jurisdiction,
            last_analysis_snapshot=analysis_snapshot,
            analysis_snapshots=snapshot_history,
            created_at=now,
            updated_at=now,
        )
        await self._repo.save(state)
        return state

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_requirements(
        pipeline: RequirementPipelineResponse | None,
    ) -> list[ExtractedRequirement]:
        if pipeline is None:
            return []
        extracted: list[ExtractedRequirement] = []
        for i, req_text in enumerate(pipeline.requirements):
            draft_id = pipeline.draft_ids[i] if i < len(pipeline.draft_ids) else None
            # Use the interview session's structured draft as the normalized
            # version if available.
            normalized: str | None = None
            if i < len(pipeline.sessions):
                session = pipeline.sessions[i]
                draft = session.draft
                if draft is not None and draft.required_data:
                    import json

                    normalized = json.dumps(
                        [item.value for item in draft.required_data if item.value],
                        ensure_ascii=False,
                    )
            extracted.append(
                ExtractedRequirement(
                    index=i,
                    original_text=req_text,
                    normalized_text=normalized,
                    draft_id=draft_id,
                )
            )
        return extracted

    @staticmethod
    def _build_analysis_summary(
        pipeline: RequirementPipelineResponse | None,
    ) -> AnalysisResultSummary | None:
        if pipeline is None:
            return None
        analysis = pipeline.analysis
        return AnalysisResultSummary(
            final_status=analysis.final_status.value,
            requirement_count=analysis.requirement_count,
            relation_count=len(analysis.merged_relations),
            issue_count=len(analysis.issues),
            suggestion_count=len(analysis.coordination_suggestions),
            top_suggestions=[s.suggested_action for s in analysis.coordination_suggestions[:5]],
            requires_human_confirmation=analysis.requires_human_confirmation,
            error_code=analysis.error_code,
        )

    @staticmethod
    def _build_evidence_summary(
        pipeline: RequirementPipelineResponse | None,
    ) -> EvidenceSummary | None:
        if pipeline is None or pipeline.analysis.evidence_review is None:
            return None
        review = pipeline.analysis.evidence_review
        # EvidenceReviewResult (semantic_conflict.py): passed, findings[],
        # reviewed_at, policy_conflict_without_evidence, etc.
        findings = getattr(review, "findings", []) or []
        return EvidenceSummary(
            status="passed" if getattr(review, "passed", False) else "flagged",
            hit_count=len(findings),
            top_titles=[
                getattr(f, "detail", "")[:200] for f in findings[:10] if getattr(f, "detail", "")
            ],
            jurisdiction_ids=list[str](),
        )

    @staticmethod
    def _extract_coverage_report(
        pipeline: RequirementPipelineResponse | None,
    ) -> CoverageReport | None:
        """Extract the coverage report from a pipeline response."""
        if pipeline is None:
            return None
        return pipeline.coverage_report

    @staticmethod
    def _extract_pending_questions(
        pipeline: RequirementPipelineResponse | None,
    ) -> list[str]:
        if pipeline is None:
            return []
        # Issues that are flagged for human confirmation
        return [
            str(issue.get("description", ""))
            for issue in pipeline.analysis.issues
            if isinstance(issue, dict)
        ][:10]

    @staticmethod
    def _build_legacy_text(response: AgentChatTurnResponse) -> str | None:
        """Build a backwards-compatible text summary string."""
        if response.pipeline is None:
            return response.answer[:4000]
        analysis = response.pipeline.analysis
        return (
            f"状态={analysis.final_status.value}；"
            f"需求 {analysis.requirement_count} 条；"
            f"关系 {len(analysis.merged_relations)} 项；"
            f"问题 {len(analysis.issues)} 项"
        )

    @staticmethod
    def _build_snapshot_history(
        pipeline: RequirementPipelineResponse | None,
        prior: ConversationState | None,
        current_snapshot: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        """Accumulate per-turn analysis snapshots oldest → newest.

        Pipeline turns (analyze/reanalyze) append their snapshot; non-pipeline
        turns carry the history forward unchanged. If no history exists yet
        (legacy state), fall back to the single prior snapshot so exports still
        render. Bounded to the last 50 entries.
        """
        history: list[dict[str, Any]] = (
            list(prior.analysis_snapshots) if prior and prior.analysis_snapshots else []
        )
        if pipeline is not None and current_snapshot is not None:
            history = history + [current_snapshot]
        elif not history and prior is not None and prior.last_analysis_snapshot:
            history = [prior.last_analysis_snapshot]
        return history[-50:]

    @staticmethod
    def _build_analysis_snapshot(
        pipeline: RequirementPipelineResponse | None,
        prior: ConversationState | None = None,
        *,
        turn_index: int | None = None,
    ) -> dict[str, Any] | None:
        """Build a structured snapshot of the most recent analysis for export.

        The snapshot captures the full analysis result (normalized requirements,
        conflict relations, evidence references, etc.) so that Word/Excel
        exporters can render reports without re-running the pipeline or calling
        any model provider. ``turn_index`` is stamped so the export builder can
        align each update turn with the post-update snapshot.
        """
        if pipeline is None:
            return None
        analysis = pipeline.analysis
        snapshot: dict[str, object] = {
            "analysis_id": analysis.analysis_id,
            "analyzed_at": analysis.analyzed_at.isoformat(),
            "final_status": analysis.final_status.value,
            "turn_index": turn_index if turn_index is not None else 0,
            "requirement_count": analysis.requirement_count,
            "requirement_ids": list(analysis.requirement_ids),
            "normalized_requirements": list(analysis.normalized_requirements),
            "merged_relations": list(analysis.merged_relations),
            "issues": list(analysis.issues),
            "coordination_suggestions": [
                s.model_dump(mode="json") for s in analysis.coordination_suggestions
            ],
            "engine_versions": dict(analysis.engine_versions),
            "notes": list(analysis.notes),
        }
        # Evidence review — store the full review result if present.
        if analysis.evidence_review is not None:
            snapshot["evidence_review"] = analysis.evidence_review.model_dump(mode="json")
        else:
            snapshot["evidence_review"] = None
        return snapshot


def _extract_jurisdiction_from_text(text: str) -> str | None:
    """Return the first jurisdiction_id matched by location hints in *text*."""
    text_lower = text.lower()
    # Ordered: more specific first (jinan before shandong).
    location_hints: list[tuple[str, list[str]]] = [
        ("jinan", ["济南", "jinan", "jn"]),
        ("shandong", ["山东", "shandong", "sd"]),
    ]
    for jid, hints in location_hints:
        if any(hint in text_lower for hint in hints):
            return jid
    return None
