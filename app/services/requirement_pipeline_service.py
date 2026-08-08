"""One-shot natural-language pipeline service (``POST /api/pipeline/run``).

Turns free-text requirement descriptions into a ready-to-export conflict
analysis in a single request:

* each text is single-shot extracted by the interview subsystem (no clarifying
  Q&A rounds — the pipeline proceeds with what it has and flags gaps honestly);
* the extracted drafts are finalized via :meth:`InterviewService.auto_complete`
  (unresolved missing fields stay flagged and are deferred for human review);
* the drafts are then analyzed by the hybrid conflict analysis service, so a
  single requirement degrades honestly to a completeness check and policy
  evidence only surfaces with two or more requirements.

Every run creates fresh interview sessions (which persist the extracted drafts
for later report export); the analysis step itself is idempotent.
"""

from __future__ import annotations

from uuid import uuid4

from app.schemas.domain import utc_now
from app.schemas.hybrid_api import HybridConflictAnalysisRequest
from app.schemas.pipeline import (
    RequirementPipelineRequest,
    RequirementPipelineResponse,
)
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.interviews import InterviewService


class RequirementPipelineService:
    """Stateless orchestration of the one-shot chat-to-report pipeline."""

    def __init__(
        self,
        *,
        interview_service: InterviewService,
        hybrid_service: HybridConflictAnalysisService,
    ) -> None:
        self._interview = interview_service
        self._hybrid = hybrid_service

    async def run(self, request: RequirementPipelineRequest) -> RequirementPipelineResponse:
        sessions = []
        draft_ids: list[str] = []
        notes: list[str] = []
        for index, text in enumerate(request.requirements, start=1):
            session = await self._interview.start(
                initial_message=text,
                document_id=None,
                data_classification=request.data_classification,
                max_question_rounds=1,
                single_shot=True,
            )
            sessions.append(session)
            draft_ids.append(str(session.draft.id))
            missing = session.draft.missing_information
            if missing:
                notes.append(
                    f"需求{index}（{session.draft.title.value}）抽取不完整，"
                    f"以下字段已标记待人工确认：{'、'.join(missing)}。"
                )
        if len(draft_ids) == 1:
            notes.append(
                "本次仅提交一条需求，结果只含完整性检查与信息缺口，不构成跨部门冲突分析；"
                "政策证据检索需两条及以上需求才会执行。"
            )
        analysis = await self._hybrid.analyze(
            HybridConflictAnalysisRequest(
                requirement_ids=draft_ids,
                enable_semantic_analysis=request.enable_semantic_analysis,
                enable_policy_evidence=request.enable_policy_evidence,
                require_human_confirmation=request.require_human_confirmation,
                include_information_gaps=True,
            )
        )
        # Truthful accounting: whether the runtime web search tool actually fired
        # during this run (looked up via the agent tool trace). Web search rides
        # on enable_policy_evidence + server-side LARA_ALLOW_WEB_SEARCH; the
        # client has no separate toggle, so we only ever report what happened.
        web_search_used = any(record.tool_name == "search_web" for record in analysis.agent_trace)
        return RequirementPipelineResponse(
            pipeline_id=f"pip-{uuid4().hex[:16]}",
            created_at=utc_now(),
            requirements=list(request.requirements),
            draft_ids=draft_ids,
            sessions=sessions,
            analysis=analysis,
            notes=notes,
            web_search_used=web_search_used,
        )
