from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.domain import (
    AgentRun,
    AgentStep,
    AgentStepStatus,
    CapabilityProfile,
    DataClassification,
    EvidenceReference,
    HumanReviewStatus,
    KnowledgeDocument,
    ProcessingStatus,
    ProvenanceType,
    RequirementDraft,
    RunStatus,
    ScenarioTemplate,
    SourceType,
    TraceableValue,
)


def traced(
    value: str,
    provenance: ProvenanceType = ProvenanceType.USER_PROVIDED,
    *,
    source_ref: str | None = None,
    confidence: float | None = None,
) -> TraceableValue[str]:
    return TraceableValue[str](
        value=value,
        provenance=provenance,
        source_ref=source_ref,
        confidence=confidence,
    )


def test_requirement_draft_preserves_field_provenance() -> None:
    requirement = RequirementDraft(
        title=traced("河道巡查需求"),
        source_type=SourceType.CHAT,
        department_alias=traced("水务部门"),
        jurisdiction_id=traced("region-a"),
        scenario_type=traced("urban_governance"),
        business_problem=traced("人工巡查覆盖不足"),
        objectives=[traced("提高问题发现时效")],
        task_objects=[traced("河道")],
        assumptions=[
            traced(
                "现场具备合法起降条件",
                ProvenanceType.AGENT_INFERRED,
                confidence=0.4,
            )
        ],
        missing_information=["frequency"],
        clarification_questions=["计划多久巡查一次？"],
        data_classification=DataClassification.PUBLIC,
    )

    assert requirement.id
    assert requirement.title.provenance is ProvenanceType.USER_PROVIDED
    assert requirement.assumptions[0].provenance is ProvenanceType.AGENT_INFERRED
    assert requirement.processing_status is ProcessingStatus.DRAFT
    assert requirement.human_review_status is HumanReviewStatus.PENDING
    assert requirement.created_at.tzinfo is not None


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {"value": "文档事实", "provenance": ProvenanceType.DOCUMENT_EXTRACTED},
            "source_ref",
        ),
        (
            {"value": "模型推断", "provenance": ProvenanceType.AGENT_INFERRED},
            "confidence",
        ),
        (
            {
                "value": "待确认",
                "provenance": ProvenanceType.PENDING_CONFIRMATION,
                "confirmed": True,
            },
            "confirmed",
        ),
    ],
)
def test_traceable_value_rejects_invalid_provenance_metadata(
    kwargs: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        TraceableValue[str](**kwargs)  # type: ignore[arg-type]


def test_requirement_rejects_updated_at_before_created_at() -> None:
    created_at = datetime.now(UTC)
    with pytest.raises(ValidationError, match="updated_at"):
        RequirementDraft(
            title=traced("测试需求"),
            source_type=SourceType.CHAT,
            department_alias=traced("测试部门"),
            jurisdiction_id=traced("region-a"),
            scenario_type=traced("urban_governance"),
            business_problem=traced("测试问题"),
            data_classification=DataClassification.SYNTHETIC,
            created_at=created_at,
            updated_at=created_at - timedelta(seconds=1),
        )


def test_supporting_domain_models_have_strict_shapes() -> None:
    evidence = EvidenceReference(
        document_id=uuid4(),
        chunk_id="chunk-001",
        title="公开材料摘要",
        source_url="https://example.com/public-source",
        quoted_summary="公开资料显示该场景可用于辅助巡查。",
        supports_claim="无人机可辅助发现河道表面异常",
        effective_at=datetime.now(UTC),
        jurisdiction_id="national",
    )
    knowledge = KnowledgeDocument(
        title="公开政策材料",
        document_type="policy",
        jurisdiction_id="national",
        department_id=None,
        scenario_types=["urban_governance"],
        source_url="https://example.com/policy",
        source_level="public",
        authority_level="reference",
        data_classification=DataClassification.PUBLIC,
        version="1.0",
        checksum="a" * 64,
    )
    capability = CapabilityProfile(
        provider_alias="模拟能力方 A",
        capability_types=["aerial_inspection"],
        supported_scenarios=["urban_governance"],
        supported_regions=["region-a"],
        is_synthetic=True,
    )
    template = ScenarioTemplate(
        scenario_type="urban_governance",
        required_fields=["jurisdiction_id", "frequency"],
        recommended_questions=["任务区域在哪里？"],
        version="1.0",
    )
    run = AgentRun(requirement_id=uuid4(), status=RunStatus.PENDING)
    step = AgentStep(
        run_id=run.run_id,
        step_name="validate_input",
        agent_name="deterministic_supervisor",
        status=AgentStepStatus.PENDING,
    )

    assert evidence.source_url is not None
    assert knowledge.checksum == "a" * 64
    assert capability.is_synthetic is True
    assert template.required_fields == ["jurisdiction_id", "frequency"]
    assert step.run_id == run.run_id


def test_evidence_summary_cannot_copy_large_source_passages() -> None:
    with pytest.raises(ValidationError):
        EvidenceReference(
            document_id=uuid4(),
            chunk_id="chunk-001",
            title="过长摘要",
            quoted_summary="x" * 501,
            supports_claim="测试",
            jurisdiction_id="national",
        )
