"""Unit tests for the one-shot natural-language pipeline service (P2-6A).

The service runs the deterministic fake extraction model over free-text
requirements, finalizes the drafts via ``auto_complete`` (deferring unresolved
missing fields), then delegates the analysis to a recording hybrid stub.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.interview.fake_model import DeterministicFakeInterviewModel
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.schemas.domain import ProcessingStatus
from app.schemas.hybrid_api import (
    HybridAnalysisUsage,
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.interviews import InterviewStatus
from app.schemas.pipeline import (
    PIPELINE_MAX_REQUIREMENTS,
    RequirementPipelineRequest,
)
from app.schemas.semantic_conflict import FinalStatus
from app.services.interviews import InterviewService
from app.services.requirement_pipeline_service import RequirementPipelineService


def _minimal_response(requirement_ids: list[str]) -> HybridConflictAnalysisResponse:
    return HybridConflictAnalysisResponse(
        analysis_id="hyb-pipeline-test",
        analyzed_at=datetime.now(UTC),
        requirement_ids=list(requirement_ids),
        requirement_count=len(requirement_ids),
        final_status=FinalStatus.COMPLETED,
        usage=HybridAnalysisUsage(),
    )


class RecordingHybridService:
    """Offline stand-in that echoes the requirement ids it was asked to analyze."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def analyze(
        self, payload: HybridConflictAnalysisRequest
    ) -> HybridConflictAnalysisResponse:
        self.calls.append(list(payload.requirement_ids))
        return _minimal_response(list(payload.requirement_ids))


def build_pipeline() -> tuple[RequirementPipelineService, RecordingHybridService]:
    interview = InterviewService(
        repository=InMemoryInterviewRepository(),
        document_repository=InMemoryDocumentRepository(),
        extraction_model=DeterministicFakeInterviewModel(),
    )
    hybrid = RecordingHybridService()
    return (
        RequirementPipelineService(interview_service=interview, hybrid_service=hybrid),
        hybrid,
    )


RICH_TEXT_1 = (
    "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
    "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
)
RICH_TEXT_2 = (
    "牵头部门是生态环境部门，区域为B区，范围是B区河道，每天1次，交付巡查报告，由生态环境部门处置。"
)


@pytest.mark.asyncio
async def test_pipeline_two_requirements_extracts_and_analyzes() -> None:
    service, hybrid = build_pipeline()
    result = await service.run(RequirementPipelineRequest(requirements=[RICH_TEXT_1, RICH_TEXT_2]))

    assert len(result.sessions) == 2
    assert all(session.status is InterviewStatus.COMPLETED for session in result.sessions)
    assert all(
        session.draft.processing_status is ProcessingStatus.READY_FOR_ANALYSIS
        for session in result.sessions
    )
    assert len(result.draft_ids) == 2
    assert hybrid.calls == [result.draft_ids]
    assert result.analysis.requirement_ids == result.draft_ids
    # Two requirements: never a single-requirement degradation note. Extraction
    # gaps are expected (the fake extractor under-extracts) and honestly noted.
    assert not any("仅提交一条需求" in note for note in result.notes)


@pytest.mark.asyncio
async def test_pipeline_thin_requirement_defers_missing_fields_and_degrades_honestly() -> None:
    service, hybrid = build_pipeline()
    result = await service.run(
        RequirementPipelineRequest(requirements=["我们想用无人机巡查河道。"])
    )

    session = result.sessions[0]
    assert session.status is InterviewStatus.COMPLETED
    # The thin text leaves required fields missing; they stay flagged AND are
    # deferred so the single-shot pipeline can proceed without interrogating.
    assert session.draft.missing_information
    assert set(session.draft.deferred_information) >= set(session.draft.missing_information)
    assert any("抽取不完整" in note for note in result.notes)
    # One requirement is honestly a completeness check, never a conflict claim.
    assert len(result.draft_ids) == 1
    assert any("仅提交一条需求" in note for note in result.notes)
    assert hybrid.calls == [result.draft_ids]


def test_pipeline_request_normalizes_whitespace() -> None:
    request = RequirementPipelineRequest(requirements=["  河道巡查  ", "环保巡查  "])
    assert request.requirements == ["河道巡查", "环保巡查"]


def test_pipeline_request_rejects_blank_requirement() -> None:
    with pytest.raises(ValidationError):
        RequirementPipelineRequest(requirements=["  ", "有效需求"])


def test_pipeline_request_rejects_too_many_requirements() -> None:
    with pytest.raises(ValidationError):
        RequirementPipelineRequest(
            requirements=[f"需求{i}" for i in range(PIPELINE_MAX_REQUIREMENTS + 1)]
        )
