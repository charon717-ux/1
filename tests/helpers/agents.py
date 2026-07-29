from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from app.schemas.agents import RequirementAgentOutput
from app.schemas.domain import (
    CapabilityProfile,
    DataClassification,
    EvidenceReference,
    HumanReviewStatus,
    ProcessingStatus,
    ProvenanceType,
    RequirementDraft,
    SourceType,
    TraceableValue,
)


def fact(value: str) -> TraceableValue[str]:
    return TraceableValue(
        value=value,
        provenance=ProvenanceType.USER_PROVIDED,
        confirmed=True,
    )


def complete_requirement(*, requirement_id: UUID | None = None) -> RequirementDraft:
    values: dict[str, object] = {}
    if requirement_id is not None:
        values["id"] = requirement_id
    return RequirementDraft(
        **values,
        title=fact("A区河道巡查需求"),
        source_type=SourceType.CHAT,
        department_alias=fact("水务部门"),
        jurisdiction_id=fact("A区"),
        scenario_type=fact("urban_governance_inspection"),
        business_problem=fact("人工巡查覆盖不足，异常发现不及时"),
        objectives=[fact("形成可人工复核的问题清单")],
        task_objects=[fact("河道")],
        area_description=fact("A区主干河道"),
        frequency=fact("每周2次"),
        timeliness_requirement=fact("30分钟内告警"),
        expected_outputs=[fact("巡查报告"), fact("标注影像")],
        required_capabilities=[fact("高清影像采集"), fact("异常识别")],
        required_data=[fact("公开底图")],
        required_integrations=[fact("事件平台")],
        stakeholders=[fact("水务部门")],
        constraints=[fact("所有结果必须人工复核")],
        data_classification=DataClassification.SYNTHETIC,
        processing_status=ProcessingStatus.READY_FOR_ANALYSIS,
        human_review_status=HumanReviewStatus.APPROVED,
    )


def incomplete_requirement() -> RequirementDraft:
    draft = complete_requirement()
    return draft.model_copy(
        update={
            "required_capabilities": [],
            "missing_information": ["required_capabilities"],
            "processing_status": ProcessingStatus.NEEDS_CLARIFICATION,
            "human_review_status": HumanReviewStatus.PENDING,
        }
    )


def evidence(*, jurisdiction_id: str = "A区") -> EvidenceReference:
    return EvidenceReference(
        document_id=UUID("00000000-0000-0000-0000-000000005001"),
        chunk_id="chunk-1",
        title="公开改写能力材料",
        source_url="https://example.com/public-case",
        quoted_summary="公开改写材料描述了影像采集与人工复核流程。",
        supports_claim="Supports the listed synthetic capability",
        effective_at=datetime(2026, 1, 1, tzinfo=UTC),
        jurisdiction_id=jurisdiction_id,
    )


def capability_profile(
    *,
    evidence_refs: list[EvidenceReference] | None = None,
    supported_regions: list[str] | None = None,
    constraints: list[str] | None = None,
) -> CapabilityProfile:
    return CapabilityProfile(
        provider_alias="模拟能力方-A",
        capability_types=["inspection_support"],
        supported_scenarios=["urban_governance_inspection"],
        supported_regions=supported_regions or ["A区"],
        equipment_capabilities=["高清影像采集"],
        data_capabilities=["公开底图"],
        platform_capabilities=["事件平台"],
        operation_capabilities=["人工复核"],
        public_qualifications=[],
        public_cases=["公开改写河道巡查案例"],
        constraints=constraints or [],
        evidence_refs=evidence_refs or [evidence()],
        is_synthetic=True,
    )


def requirement_agent_output() -> RequirementAgentOutput:
    return RequirementAgentOutput(
        requirement_id=complete_requirement().id,
        is_complete=True,
        missing_fields=[],
        required_capabilities=["高清影像采集", "异常识别"],
        required_data=["公开底图"],
        required_integrations=["事件平台"],
        needs_user_input=False,
    )


DEFAULT_RUN_DATE = date(2026, 7, 16)
