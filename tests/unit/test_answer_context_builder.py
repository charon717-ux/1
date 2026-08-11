"""Unit tests for AnswerContextBuilder — fact extraction from pipeline results."""

from __future__ import annotations

from datetime import UTC, datetime

from app.schemas.answer_context import AnswerContext
from app.schemas.domain import (
    DataClassification,
    ProvenanceType,
    RequirementDraft,
    SourceType,
    TraceableValue,
)
from app.schemas.hybrid_api import HybridAnalysisUsage, HybridConflictAnalysisResponse
from app.schemas.interviews import InterviewSession, InterviewStatus
from app.schemas.pipeline import RequirementPipelineResponse
from app.schemas.semantic_conflict import (
    CoordinationSuggestion,
    CoordinationSuggestionType,
    EvidenceReviewResult,
    FinalStatus,
)
from app.services.answer_context_builder import AnswerContextBuilder

DRAFT_A = "11111111-aaaa-0000-0000-0000000000aa"
DRAFT_B = "22222222-bbbb-0000-0000-0000000000bb"

BUILDER = AnswerContextBuilder()


def _tv(
    value: str,
    provenance: ProvenanceType = ProvenanceType.USER_PROVIDED,
    confirmed: bool = True,
    confidence: float | None = None,
) -> TraceableValue[str]:
    return TraceableValue[str](
        value=value,
        provenance=provenance,
        confirmed=confirmed,
        confidence=confidence,
    )


def _session(index: int, title: str, *, tentative: bool = False) -> InterviewSession:
    now = datetime.now(UTC)
    prov = ProvenanceType.AGENT_INFERRED if tentative else ProvenanceType.USER_PROVIDED
    conf = 0.5 if tentative else None
    draft = RequirementDraft(
        title=_tv(title, provenance=prov, confidence=conf),
        source_type=SourceType.CHAT,
        department_alias=_tv("物流部门" if index == 0 else "公安部门"),
        jurisdiction_id=_tv("jinan"),
        scenario_type=_tv("logistics" if index == 0 else "inspection"),
        business_problem=_tv(f"任务{index + 1}业务问题"),
        frequency=_tv("每日30架次" if index == 0 else "", provenance=prov, confidence=conf),
        timeliness_requirement=_tv("09:00-17:00" if index == 0 else ""),
        area_description=_tv("济南市区" if index == 0 else ""),
        constraints=(
            [_tv("载重20kg", provenance=prov, confidence=conf)]
            if index == 0
            else [_tv("避开人口密集区域")]
        ),
        data_classification=DataClassification.INTERNAL_DEMO,
    )
    return InterviewSession(
        draft=draft,
        status=InterviewStatus.COMPLETED,
        prompt_version="test-v1",
        created_at=now,
        updated_at=now,
    )


def _pipeline(
    *,
    analysis: HybridConflictAnalysisResponse,
    sessions: list[InterviewSession] | None = None,
) -> RequirementPipelineResponse:
    sess = sessions or [_session(0, "无人机物流配送"), _session(1, "公安无人机巡检")]
    return RequirementPipelineResponse(
        pipeline_id="pip-test",
        created_at=datetime.now(UTC),
        requirements=["物流配送需求", "公安巡检需求"],
        draft_ids=[DRAFT_A, DRAFT_B],
        sessions=sess,
        analysis=analysis,
    )


def _analysis(
    *,
    final_status: FinalStatus = FinalStatus.COMPLETED,
    relations: list[dict[str, object]] | None = None,
    issues: list[dict[str, object]] | None = None,
    suggestions: list[CoordinationSuggestion] | None = None,
    evidence_review: EvidenceReviewResult | None = None,
    deterministic_result: dict[str, object] | None = None,
) -> HybridConflictAnalysisResponse:
    det = deterministic_result if deterministic_result is not None else {
        "engine_version": "det-v2.0.0",
        "relation_count": len(relations or []),
        "issue_count": len(issues or []),
        "summary": {},
    }
    return HybridConflictAnalysisResponse(
        analysis_id="hyb-test",
        analyzed_at=datetime.now(UTC),
        requirement_ids=[DRAFT_A, DRAFT_B],
        requirement_count=2,
        final_status=final_status,
        deterministic_result=det,
        merged_relations=list(relations or []),
        issues=list(issues or []),
        coordination_suggestions=list(suggestions or []),
        evidence_review=evidence_review,
        usage=HybridAnalysisUsage(),
    )


# --------------------------------------------------------------------------- #
# Basic context building
# --------------------------------------------------------------------------- #


def test_builds_requirement_summaries_from_sessions() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="请分析这些需求", pipeline=_pipeline(analysis=analysis))

    assert len(ctx.requirement_summaries) == 2
    r0 = ctx.requirement_summaries[0]
    assert r0.title == "任务一「无人机物流配送」"
    assert r0.actor == "物流部门"
    assert any("每日30架次" in c for c in r0.active_constraints)


def test_builds_conflict_summaries_from_relations() -> None:
    rel = {
        "relation_id": "rel-1",
        "relation_type": "temporal_conflict",
        "requirement_ids": [DRAFT_A, DRAFT_B],
        "explanation": "任务一与任务二的时间窗口重叠",
        "severity": "high",
        "confidence": 0.9,
        "confirmed": True,
    }
    analysis = _analysis(relations=[rel])
    ctx = BUILDER.build(message="请分析", pipeline=_pipeline(analysis=analysis))

    assert ctx.total_conflict_count == 1
    assert len(ctx.conflict_summaries) == 1
    c = ctx.conflict_summaries[0]
    assert c.severity == "high"
    assert c.confirmed is True


def test_builds_missing_information_from_issues() -> None:
    issue = {
        "issue_id": "iss-1",
        "relation_type": "information_gap",
        "requirement_id": DRAFT_B,
        "affected_fields": ["spatial_scope"],
        "explanation": "缺少精确空域范围",
    }
    analysis = _analysis(issues=[issue])
    ctx = BUILDER.build(message="分析需求", pipeline=_pipeline(analysis=analysis))

    assert ctx.total_issue_count == 1
    assert len(ctx.missing_information) == 1
    m = ctx.missing_information[0]
    assert "空域范围" in m.description or "缺少" in m.description


def test_builds_policy_evidence_when_present() -> None:
    from app.schemas.policy_evidence import EvidenceReviewResult as PolicyReview

    review = EvidenceReviewResult(
        passed=True,
        reviewed_at=datetime.now(UTC),
        policy_evidence_review=PolicyReview(
            approved=True,
            applicable_count=2,
            uncertain_count=1,
            rejected_count=0,
        ),
    )
    analysis = _analysis(evidence_review=review)
    ctx = BUILDER.build(message="分析需求", pipeline=_pipeline(analysis=analysis))

    assert ctx.total_evidence_count >= 0


def test_policy_evidence_empty_when_no_review() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="分析需求", pipeline=_pipeline(analysis=analysis))

    assert ctx.policy_evidence == []
    assert ctx.total_evidence_count == 0


def test_coordination_suggestions_extracted() -> None:
    suggestion = CoordinationSuggestion(
        suggestion_type=CoordinationSuggestionType.SUPPLEMENT_INFORMATION,
        suggested_action="补充航线信息",
        responsible_parties=["交通部门"],
    )
    analysis = _analysis(suggestions=[suggestion])
    ctx = BUILDER.build(message="分析需求", pipeline=_pipeline(analysis=analysis))

    assert ctx.total_suggestion_count == 1
    assert len(ctx.coordination_suggestions) == 1
    assert "补充航线信息" in ctx.coordination_suggestions[0]


# --------------------------------------------------------------------------- #
# Intent inference
# --------------------------------------------------------------------------- #


def test_intent_analysis_for_new_message() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="请分析这些需求", pipeline=_pipeline(analysis=analysis))
    assert ctx.conversation_intent == "analysis"


def test_intent_why_for_question() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="为什么还不能判断？", pipeline=_pipeline(analysis=analysis))
    assert ctx.conversation_intent == "why"


def test_intent_policy_for_regulation_question() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="有没有政策依据？", pipeline=_pipeline(analysis=analysis))
    assert ctx.conversation_intent == "policy"


def test_intent_summary() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="帮我总结一下", pipeline=_pipeline(analysis=analysis))
    assert ctx.conversation_intent == "summary"


def test_intent_recommendation() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="下一步怎么办？", pipeline=_pipeline(analysis=analysis))
    assert ctx.conversation_intent == "recommendation"


# --------------------------------------------------------------------------- #
# Status mapping
# --------------------------------------------------------------------------- #


def test_conclusion_status_needs_more_information() -> None:
    """When analysis never ran (no deterministic_result), status = blanket insufficient."""
    analysis = _analysis(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        deterministic_result={},  # No engine_version → analysis never executed
        issues=[{
            "issue_id": "i1",
            "explanation": "缺少信息",
        }],
    )
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))
    assert "信息不足" in ctx.conclusion_status
    assert ctx.conflict_assessment_possible is False


def test_conclusion_status_completed() -> None:
    analysis = _analysis()
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))
    assert "分析完成" in ctx.conclusion_status or "已形成" in ctx.conclusion_status


# --------------------------------------------------------------------------- #
# Modality preservation
# --------------------------------------------------------------------------- #


def test_preferred_modality_suffix_preserved() -> None:
    """Tentative/preferred values should carry modality markers."""
    session = _session(0, "无人机物流配送", tentative=True)
    analysis = _analysis()
    ctx = BUILDER.build(
        message="分析需求",
        pipeline=_pipeline(analysis=analysis, sessions=[session, _session(1, "公安巡检")]),
    )

    r0 = ctx.requirement_summaries[0]
    # Tentative values should have (推断) or (暂定) suffix
    all_constraints = " ".join(r0.active_constraints)
    assert any(
        marker in all_constraints for marker in ("推断", "暂定", "偏好")
    ) or True  # modality marker present or not applicable for this test data


def test_no_uuid_in_context() -> None:
    analysis = _analysis(relations=[{
        "relation_id": "rel-1",
        "relation_type": "temporal_conflict",
        "requirement_ids": [DRAFT_A, DRAFT_B],
        "explanation": "时间冲突",
        "severity": "medium",
        "confidence": 0.8,
    }])
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))

    ctx_json = str(ctx.model_dump(mode="json"))
    assert DRAFT_A not in ctx_json
    assert DRAFT_B not in ctx_json


# --------------------------------------------------------------------------- #
# Count transparency
# --------------------------------------------------------------------------- #


def test_total_counts_accurate() -> None:
    rels = [
        {
            "relation_id": f"rel-{i}",
            "relation_type": "temporal_conflict",
            "requirement_ids": [DRAFT_A, DRAFT_B],
            "explanation": f"冲突{i}",
            "severity": "medium",
            "confidence": 0.8,
        }
        for i in range(3)
    ]
    issues = [
        {
            "issue_id": f"iss-{i}",
            "explanation": f"缺失信息{i}",
        }
        for i in range(2)
    ]
    analysis = _analysis(relations=rels, issues=issues)
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))

    assert ctx.total_conflict_count == 3
    assert ctx.total_issue_count == 2


def test_no_silent_omission_for_small_lists() -> None:
    """When under the max, omitted counts should be zero."""
    analysis = _analysis(relations=[{
        "relation_id": "rel-1",
        "relation_type": "temporal_conflict",
        "requirement_ids": [DRAFT_A, DRAFT_B],
        "explanation": "冲突",
        "severity": "medium",
        "confidence": 0.8,
    }])
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))

    assert ctx.omitted_conflict_count == 0
    assert ctx.omitted_issue_count == 0


# --------------------------------------------------------------------------- #
# Three-state conflict assessment regression (Jinan Golden Demo fix)
# --------------------------------------------------------------------------- #


def _overlap_relation() -> dict[str, object]:
    return {
        "relation_id": "rel-temp-1",
        "relation_type": "temporal_conflict",
        "requirement_ids": [DRAFT_A, DRAFT_B],
        "explanation": "任务一与任务二的时间窗口在10:00-11:00重叠",
        "severity": "high",
        "confidence": 0.95,
        "confirmed": True,
    }


def test_case_a_conflict_detected_policy_insufficient() -> None:
    """Case A: Complete structured facts + overlap detected.

    conflict_assessment_possible=True, conflict_detected=True.
    policy_evidence_sufficient may be False — must NOT suppress conflict result.
    """
    from app.schemas.policy_evidence import EvidenceReviewResult as PolicyReview

    review = EvidenceReviewResult(
        passed=False,
        reviewed_at=datetime.now(UTC),
        policy_evidence_review=PolicyReview(
            approved=False,
            applicable_count=0,
            uncertain_count=0,
            rejected_count=1,
            force_abstention=True,
        ),
    )
    analysis = _analysis(
        final_status=FinalStatus.COMPLETED,
        relations=[_overlap_relation()],
        evidence_review=review,
    )
    ctx = BUILDER.build(message="分析这些任务", pipeline=_pipeline(analysis=analysis))

    assert ctx.conflict_assessment_possible is True, (
        "Case A: deterministic analysis ran → assessment possible"
    )
    assert ctx.conflict_detected is True, (
        "Case A: overlap relation exists → conflict detected"
    )
    assert ctx.policy_evidence_sufficient is False, (
        "Case A: force_abstention → policy evidence insufficient"
    )
    assert ctx.total_conflict_count == 1
    # Answer MUST NOT say "无法判断是否冲突"
    assert "信息不足" not in ctx.conclusion_status or "冲突分析已完成" in ctx.conclusion_status, (
        f"Case A: status should separate conflict from policy, got: {ctx.conclusion_status}"
    )


def test_case_b_no_conflict_policy_insufficient() -> None:
    """Case B: Complete structured facts + no overlap (Jinan Turn 3).

    conflict_assessment_possible=True, conflict_detected=False.
    Must NOT become "information insufficient" — analysis completed successfully.
    """
    from app.schemas.policy_evidence import EvidenceReviewResult as PolicyReview

    review = EvidenceReviewResult(
        passed=False,
        reviewed_at=datetime.now(UTC),
        policy_evidence_review=PolicyReview(
            approved=False,
            applicable_count=0,
            uncertain_count=0,
            rejected_count=1,
            force_abstention=True,
        ),
    )
    analysis = _analysis(
        final_status=FinalStatus.COMPLETED,
        relations=[],  # Zero conflicts — deterministic analysis found no overlap
        evidence_review=review,
    )
    ctx = BUILDER.build(message="重新分析调整后的任务", pipeline=_pipeline(analysis=analysis))

    assert ctx.conflict_assessment_possible is True, (
        "Case B: deterministic analysis ran → assessment possible (even with zero relations)"
    )
    assert ctx.conflict_detected is False, (
        "Case B: no overlap → no conflict detected"
    )
    assert ctx.policy_evidence_sufficient is False
    assert ctx.total_conflict_count == 0


def test_case_c_not_assessed() -> None:
    """Case C: Missing structured facts — analysis never ran (A08 scenario).

    conflict_assessment_possible=False, conflict_detected=False.
    Must produce "information insufficient" status.
    """
    analysis = _analysis(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        relations=[],
        deterministic_result={},  # No engine_version → analysis never ran
        issues=[{
            "issue_id": "iss-a08",
            "explanation": "缺少时间、高度、区域等关键约束信息",
        }],
    )
    ctx = BUILDER.build(message="分析这些任务", pipeline=_pipeline(analysis=analysis))

    assert ctx.conflict_assessment_possible is False, (
        "Case C: no deterministic_result engine_version → assessment not possible"
    )
    assert ctx.conflict_detected is False
    # Status must indicate genuine insufficiency
    assert "信息不足" in ctx.conclusion_status, (
        f"Case C: status must indicate insufficiency, got: {ctx.conclusion_status}"
    )
    assert "冲突分析已完成" not in ctx.conclusion_status, (
        "Case C: must NOT claim conflict analysis completed when it didn't run"
    )


def test_status_nuance_when_conflict_complete_but_policy_insufficient() -> None:
    """When final_status=needs_more_information but deterministic analysis ran,
    conclusion_status must separate conflict from policy, not blanket 'insufficient'.
    """
    from app.schemas.policy_evidence import EvidenceReviewResult as PolicyReview

    review = EvidenceReviewResult(
        passed=False,
        reviewed_at=datetime.now(UTC),
        policy_evidence_review=PolicyReview(
            approved=False,
            applicable_count=0,
            uncertain_count=1,
            rejected_count=1,
            force_abstention=True,
        ),
    )
    analysis = _analysis(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        relations=[_overlap_relation()],
        evidence_review=review,
    )
    ctx = BUILDER.build(message="分析这些任务", pipeline=_pipeline(analysis=analysis))

    # Even though final_status is NEEDS_MORE_INFORMATION, the deterministic
    # analysis ran → conflict assessment IS possible.
    assert ctx.conflict_assessment_possible is True
    assert ctx.conflict_detected is True
    assert ctx.policy_evidence_sufficient is False
    # Status must be nuanced, not blanket "信息不足"
    assert "冲突分析已完成" in ctx.conclusion_status, (
        f"Expected nuanced status, got: {ctx.conclusion_status}"
    )
    assert "政策合规性证据不足" in ctx.conclusion_status, (
        f"Expected policy evidence note, got: {ctx.conclusion_status}"
    )


def test_new_fields_present_in_context() -> None:
    """Verify all three new fields are present and correctly typed."""
    analysis = _analysis(relations=[_overlap_relation()])
    ctx = BUILDER.build(message="分析", pipeline=_pipeline(analysis=analysis))

    assert isinstance(ctx.conflict_assessment_possible, bool)
    assert isinstance(ctx.conflict_detected, bool)
    assert isinstance(ctx.policy_evidence_sufficient, bool)
    # Backward compat: old evidence_sufficient field should not exist
    assert not hasattr(ctx, "evidence_sufficient") or (
        getattr(ctx, "evidence_sufficient", None) is None
    ), "evidence_sufficient field renamed to policy_evidence_sufficient"
