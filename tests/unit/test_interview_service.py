from __future__ import annotations

import pytest

from app.interview.dialogue import InterviewDialogueModel
from app.interview.fake_model import DeterministicFakeInterviewModel, InterviewExtractionModel
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.schemas.domain import (
    DataClassification,
    HumanReviewStatus,
    ProcessingStatus,
    ProvenanceType,
)
from app.schemas.interviews import ExtractedRequirementFields, InterviewRole, InterviewStatus
from app.services.document_ingestion import DocumentIngestionService
from app.services.interviews import InterviewError, InterviewService


def build_service(
    *,
    interview_repository: InMemoryInterviewRepository | None = None,
    document_repository: InMemoryDocumentRepository | None = None,
    dialogue_model: InterviewDialogueModel | None = None,
    extraction_model: InterviewExtractionModel | None = None,
) -> InterviewService:
    return InterviewService(
        repository=interview_repository or InMemoryInterviewRepository(),
        document_repository=document_repository or InMemoryDocumentRepository(),
        extraction_model=extraction_model or DeterministicFakeInterviewModel(),
        dialogue_model=dialogue_model,
        max_questions_per_round=3,
    )


@pytest.mark.asyncio
async def test_agent_inferred_title_without_scenario_uses_conservative_confidence() -> None:
    class TitleOnlyExtractionModel:
        prompt_version = "title-only-v1"

        async def extract(self, text: str) -> ExtractedRequirementFields:
            return ExtractedRequirementFields(title="无人机物流协同评估")

    session = await build_service(extraction_model=TitleOnlyExtractionModel()).start(
        initial_message="请评估无人机物流配送的可行性。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    assert session.draft.title.provenance is ProvenanceType.AGENT_INFERRED
    assert session.draft.title.confidence == 0.5


@pytest.mark.parametrize(
    ("message", "expected_scenario"),
    [
        ("我们需要开展城市河道巡查。", "urban_governance_inspection"),
        ("我们需要开展防汛应急巡查。", "emergency_flood_control"),
        ("我们需要开展桥梁基础设施巡检。", "infrastructure_inspection"),
    ],
)
@pytest.mark.asyncio
async def test_fake_model_classifies_three_supported_scenarios_without_network(
    message: str,
    expected_scenario: str,
) -> None:
    session = await build_service().start(
        initial_message=message,
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    assert session.draft.scenario_type.value == expected_scenario


@pytest.mark.asyncio
async def test_start_interview_extracts_only_supported_values_and_prioritizes_gaps() -> None:
    session = await build_service().start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    assert session.draft.scenario_type.value == "urban_governance_inspection"
    assert session.draft.scenario_type.provenance is ProvenanceType.AGENT_INFERRED
    assert [item.value for item in session.draft.task_objects] == ["河道"]
    assert session.draft.task_objects[0].provenance is ProvenanceType.USER_PROVIDED
    assert session.draft.assumptions == []
    assert {
        "jurisdiction_id",
        "area_description",
        "frequency",
        "timeliness_requirement",
        "expected_outputs",
        "stakeholders",
    } <= set(session.draft.missing_information)
    assert session.draft.clarification_questions == [
        "任务所在地区或管辖区域是什么？",
        "具体作业区域和范围如何描述？",
        "计划以什么频率执行任务？",
    ]
    assert session.status is InterviewStatus.WAITING_FOR_USER


@pytest.mark.asyncio
async def test_start_interview_uses_dialogue_model_without_delegating_gap_selection() -> None:
    class RecordingDialogueModel:
        def __init__(self) -> None:
            self.questions: list[str] = []
            self.known_facts: list[str] = []

        async def compose_follow_up(
            self,
            *,
            questions: list[str],
            known_facts: list[str],
        ) -> str:
            self.questions = questions
            self.known_facts = known_facts
            return "我已记录河道巡查场景。接下来想确认任务区域、具体范围和执行频率。"

    dialogue_model = RecordingDialogueModel()
    session = await build_service(dialogue_model=dialogue_model).start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    assert dialogue_model.questions == session.draft.clarification_questions
    assert any("河道" in fact for fact in dialogue_model.known_facts)
    assert session.messages[-1].content == (
        "我已记录河道巡查场景。接下来想确认任务区域、具体范围和执行频率。"
    )


@pytest.mark.asyncio
async def test_answer_merges_user_facts_and_moves_complete_draft_to_review() -> None:
    service = build_service()
    session = await service.start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    updated = await service.answer(
        session.session_id,
        (
            "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
            "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
        ),
    )

    assert updated.draft.missing_information == []
    assert updated.draft.clarification_questions == []
    assert updated.draft.processing_status is ProcessingStatus.REVIEW_PENDING
    assert updated.status is InterviewStatus.READY_FOR_REVIEW
    assert updated.draft.jurisdiction_id.value == "A区"
    assert updated.draft.jurisdiction_id.provenance is ProvenanceType.USER_PROVIDED
    assert {item.value for item in updated.draft.expected_outputs} == {"巡查报告", "标注影像"}


@pytest.mark.asyncio
async def test_unknown_input_remains_pending_instead_of_inventing_facts() -> None:
    session = await build_service().start(
        initial_message="希望评估一个新想法。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=2,
    )

    assert session.draft.scenario_type.value == "unknown"
    assert session.draft.scenario_type.provenance is ProvenanceType.PENDING_CONFIRMATION
    assert session.draft.task_objects == []
    assert session.draft.assumptions == []
    assert "scenario_type" in session.draft.missing_information


@pytest.mark.asyncio
async def test_question_round_limit_stops_automatic_follow_up() -> None:
    service = build_service()
    session = await service.start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=1,
    )

    updated = await service.answer(session.session_id, "我再核实一下。")

    assert updated.question_round == 1
    assert updated.status is InterviewStatus.QUESTION_LIMIT_REACHED
    assert updated.draft.clarification_questions == []
    assert updated.draft.processing_status is ProcessingStatus.NEEDS_CLARIFICATION


@pytest.mark.asyncio
async def test_user_can_defer_unknown_details_without_repeated_follow_up() -> None:
    service = build_service()
    session = await service.start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )
    initially_missing = session.draft.missing_information.copy()

    updated = await service.answer(
        session.session_id,
        "其他细节暂时没有办法确认，请先记录为待确认。",
    )

    assert updated.status is InterviewStatus.READY_FOR_REVIEW
    assert updated.draft.clarification_questions == []
    assert updated.draft.missing_information == initially_missing
    assert updated.draft.deferred_information == initially_missing
    assert updated.messages[-1].role is InterviewRole.ASSISTANT
    assert "不会继续重复追问" in updated.messages[-1].content

    confirmed = await service.confirm(updated.session_id)
    assert confirmed.status is InterviewStatus.COMPLETED
    assert confirmed.draft.missing_information == initially_missing


@pytest.mark.asyncio
async def test_human_edit_replaces_fields_with_confirmed_user_provenance() -> None:
    service = build_service()
    session = await service.start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )

    updated = await service.edit_draft(
        session.session_id,
        {"jurisdiction_id": "B区", "expected_outputs": ["巡查报告"]},
    )

    assert updated.draft.jurisdiction_id.value == "B区"
    assert updated.draft.jurisdiction_id.confirmed is True
    assert updated.draft.jurisdiction_id.provenance is ProvenanceType.USER_PROVIDED
    assert updated.draft.expected_outputs[0].confirmed is True

    with pytest.raises(InterviewError) as exc_info:
        await service.edit_draft(session.session_id, {"processing_status": "completed"})
    assert exc_info.value.code == "FIELD_NOT_EDITABLE"


@pytest.mark.asyncio
async def test_confirm_requires_complete_draft_and_records_human_approval() -> None:
    service = build_service()
    incomplete = await service.start(
        initial_message="我们想用无人机巡查河道。",
        document_id=None,
        data_classification=DataClassification.SYNTHETIC,
        max_question_rounds=5,
    )
    with pytest.raises(InterviewError) as exc_info:
        await service.confirm(incomplete.session_id)
    assert exc_info.value.code == "REQUIREMENT_INCOMPLETE"

    complete = await service.answer(
        incomplete.session_id,
        (
            "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
            "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
        ),
    )
    confirmed = await service.confirm(complete.session_id)

    assert confirmed.status is InterviewStatus.COMPLETED
    assert confirmed.draft.processing_status is ProcessingStatus.READY_FOR_ANALYSIS
    assert confirmed.draft.human_review_status is HumanReviewStatus.APPROVED


@pytest.mark.asyncio
async def test_document_source_preserves_document_provenance() -> None:
    document_repository = InMemoryDocumentRepository()
    document = await DocumentIngestionService(repository=document_repository).ingest(
        filename="调研纪要.txt",
        declared_mime="text/plain",
        content="水务部门拟在A区开展河道巡查。".encode(),
        data_classification=DataClassification.SYNTHETIC,
        classification_confirmed=True,
    )

    session = await build_service(document_repository=document_repository).start(
        initial_message=None,
        document_id=document.document_id,
        data_classification=None,
        max_question_rounds=5,
    )

    assert session.draft.source_type.value == "txt"
    assert session.draft.department_alias.provenance is ProvenanceType.DOCUMENT_EXTRACTED
    assert session.draft.department_alias.source_ref == f"document:{document.document_id}"


@pytest.mark.asyncio
async def test_chat_security_precheck_rejects_sensitive_value_without_persisting_it() -> None:
    repository = InMemoryInterviewRepository()
    service = build_service(interview_repository=repository)
    raw_phone = "13800138000"

    with pytest.raises(InterviewError) as exc_info:
        await service.start(
            initial_message=f"联系人手机号是{raw_phone}",
            document_id=None,
            data_classification=DataClassification.SYNTHETIC,
            max_question_rounds=5,
        )

    assert exc_info.value.code == "SENSITIVE_DATA_DETECTED"
    assert repository.sessions == {}
    assert raw_phone not in str(exc_info.value)
