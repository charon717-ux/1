from __future__ import annotations

from datetime import UTC, datetime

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
from app.services.response_generation import AnalysisResponseGenerator

DRAFT_A = "11111111-aaaa-0000-0000-0000000000aa"
DRAFT_B = "22222222-bbbb-0000-0000-0000000000bb"


def _trace(value: str) -> TraceableValue[str]:
    return TraceableValue[str](value=value, provenance=ProvenanceType.USER_PROVIDED)


def _session(index: int, title: str) -> InterviewSession:
    now = datetime.now(UTC)
    draft = RequirementDraft(
        title=_trace(title),
        source_type=SourceType.CHAT,
        department_alias=_trace("低空经济管理部门" if index == 0 else "公安部门"),
        jurisdiction_id=_trace("jinan"),
        scenario_type=_trace("logistics" if index == 0 else "inspection"),
        business_problem=_trace(f"任务{index + 1}业务问题"),
        data_classification=DataClassification.INTERNAL_DEMO,
    )
    return InterviewSession(
        draft=draft,
        status=InterviewStatus.COMPLETED,
        prompt_version="test-v1",
        created_at=now,
        updated_at=now,
    )


def _relation(
    *,
    relation_type: str = "temporal_conflict",
    explanation: str | None = None,
    severity: str = "high",
    requires_human_review: bool = False,
) -> dict[str, object]:
    return {
        "relation_id": "rel-1",
        "relation_type": relation_type,
        "requirement_ids": [DRAFT_A, DRAFT_B],
        "conflicting_fields": ["time_window"],
        "explanation": explanation
        or (
            f"需求 {DRAFT_A}（禁止）与需求 {DRAFT_B}（运行）针对同一对象"
            "且时间窗口重叠，存在时间性冲突。"
        ),
        "severity": severity,
        "confidence": 0.9,
        "judgment_source": "rule",
        "rule_id": "TEMPORAL_ALLOW_PROHIBIT_OVERLAP",
        "evidence_values": {},
        "requires_human_review": requires_human_review,
    }


def _issue() -> dict[str, object]:
    return {
        "issue_id": "iss-1",
        "relation_type": "information_gap",
        "requirement_id": DRAFT_B,
        "affected_fields": ["spatial_scope"],
        "explanation": f"需求 {DRAFT_B} 缺少精确航线与空域范围。",
        "severity": "medium",
        "confidence": 0.7,
        "judgment_source": "rule",
        "rule_id": "INFORMATION_GAP_SPATIAL_SCOPE",
        "evidence_values": {},
        "requires_human_review": True,
    }


def _pipeline(
    *,
    analysis: HybridConflictAnalysisResponse,
    with_sessions: bool = True,
    requirements: list[str] | None = None,
    draft_ids: list[str] | None = None,
) -> RequirementPipelineResponse:
    reqs = requirements or ["任务A物流配送需求描述", "任务B公安巡检需求描述"]
    ids = draft_ids or [DRAFT_A, DRAFT_B]
    sessions = (
        [_session(0, "无人机物流配送"), _session(1, "公安无人机巡检")] if with_sessions else []
    )
    return RequirementPipelineResponse(
        pipeline_id="pip-test",
        created_at=datetime.now(UTC),
        requirements=reqs,
        draft_ids=ids,
        sessions=sessions,
        analysis=analysis,
    )


def _analysis(
    *,
    final_status: FinalStatus = FinalStatus.COMPLETED,
    relations: list[dict[str, object]] | None = None,
    issues: list[dict[str, object]] | None = None,
    suggestions: list[CoordinationSuggestion] | None = None,
    evidence_review: EvidenceReviewResult | None = None,
    requirement_count: int = 2,
    error_code: str | None = None,
) -> HybridConflictAnalysisResponse:
    return HybridConflictAnalysisResponse(
        analysis_id="hyb-test",
        analyzed_at=datetime.now(UTC),
        requirement_ids=[DRAFT_A, DRAFT_B],
        requirement_count=requirement_count,
        final_status=final_status,
        error_code=error_code,
        merged_relations=list(relations or []),
        issues=list(issues or []),
        coordination_suggestions=list(suggestions or []),
        evidence_review=evidence_review,
        usage=HybridAnalysisUsage(),
    )


def _suggestion(
    text: str = "建议补充两任务的具体飞行路线与空域范围后再做最终判定",
) -> CoordinationSuggestion:
    return CoordinationSuggestion(
        suggestion_type=CoordinationSuggestionType.SUPPLEMENT_INFORMATION,
        suggested_action=text,
        responsible_parties=["公安部门", "交通部门"],
    )


GENERATOR = AnalysisResponseGenerator()


# --------------------------------------------------------------------------- #
# Completed analysis with conflicts
# --------------------------------------------------------------------------- #


def test_completed_with_relations_reads_as_a_real_answer() -> None:
    analysis = _analysis(relations=[_relation()], issues=[_issue()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert answer.startswith("分析完成。")
    assert "共检出 1 项冲突/关系" in answer
    assert "任务一「低空经济管理部门无人机物流配送任务」" in answer
    assert "任务二「公安部门无人机巡检任务」" in answer
    assert "时间安排冲突" in answer
    assert "【高】" not in answer
    assert "【冲突与风险】" not in answer
    assert "【任务概览】" not in answer
    assert "【待确认事项】" not in answer
    assert "\n\n" in answer


def test_rule_explanation_swaps_uuids_for_task_labels() -> None:
    analysis = _analysis(relations=[_relation()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert DRAFT_A not in answer
    assert DRAFT_B not in answer
    assert "需求 任务一「无人机物流配送」" not in answer
    assert "低空经济管理部门无人机物流配送任务（禁止）与公安部门无人机巡检任务（运行）" in answer


def test_rule_explanation_removes_internal_operate_role() -> None:
    relation = _relation(
        explanation=f"需求 {DRAFT_A}（operate）与需求 {DRAFT_B} (operate) 存在冲突。"
    )
    answer = GENERATOR.generate("analyze", _pipeline(analysis=_analysis(relations=[relation])))

    assert "低空经济管理部门无人机物流配送任务与公安部门无人机巡检任务存在冲突" in answer
    assert "operate" not in answer.lower()


def test_human_review_relation_is_flagged() -> None:
    analysis = _analysis(relations=[_relation(requires_human_review=True)])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "需人工复核" in answer


def test_pending_issues_explain_why_information_is_needed() -> None:
    analysis = _analysis(issues=[_issue()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "缺少精确航线与空域范围" in answer
    assert "会影响" in answer


def test_positional_labels_used_when_no_sessions_available() -> None:
    analysis = _analysis(relations=[_relation()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis, with_sessions=False))

    assert "任务一" in answer
    assert "任务二" in answer
    assert DRAFT_A not in answer
    assert DRAFT_B not in answer


# --------------------------------------------------------------------------- #
# Degraded / informational states
# --------------------------------------------------------------------------- #


def test_needs_more_information_uses_natural_language_not_raw_enum() -> None:
    analysis = _analysis(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        issues=[_issue()],
    )
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "当前信息不足以形成确定性结论" in answer
    assert "needs_more_information" not in answer


def test_failed_state_reports_inability_without_leaking_metadata() -> None:
    analysis = _analysis(
        final_status=FinalStatus.FAILED,
        error_code="DETERMINISTIC_ENGINE_ERROR",
    )
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "本次分析未能完成" in answer


def test_no_conflicts_no_gaps_reads_as_clean() -> None:
    analysis = _analysis()
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "未检出明确冲突关系" in answer
    assert "【冲突与风险】" not in answer
    assert "【待确认事项】" not in answer


def test_completed_clean_reanalysis_drops_stale_information_gap_suggestion() -> None:
    """Turn3 must not invent a pending item after every structured issue is gone."""
    analysis = _analysis(
        suggestions=[
            _suggestion("语义分析因信息或证据不足未能给出结论，请补充相关材料后重新分析。")
        ]
    )

    answer = GENERATOR.generate("reanalyze", _pipeline(analysis=analysis))

    for forbidden in ("信息不足", "证据不足", "补充相关材料", "待确认", "待核验"):
        assert forbidden not in answer


def test_reanalyze_action_acknowledges_the_adjustment() -> None:
    analysis = _analysis(relations=[_relation()])
    answer = GENERATOR.generate("reanalyze", _pipeline(analysis=analysis))

    assert answer.startswith("已按你的调整重新分析。")


# --------------------------------------------------------------------------- #
# Evidence and suggestions
# --------------------------------------------------------------------------- #


def test_policy_evidence_is_expressed_in_prose_without_report_heading() -> None:
    from app.schemas.policy_evidence import EvidenceReviewResult as PolicyReview

    review = EvidenceReviewResult(
        passed=True,
        reviewed_at=datetime.now(UTC),
        policy_evidence_review=PolicyReview(
            approved=True,
            applicable_count=2,
            uncertain_count=0,
            rejected_count=0,
        ),
    )
    analysis = _analysis(relations=[_relation()], evidence_review=review)
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "已对 2 条政策证据完成核验并确认适用" in answer
    assert "【政策依据】" not in answer


def test_absent_policy_evidence_is_stated_explicitly() -> None:
    analysis = _analysis(relations=[_relation()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "未形成可直接政策依据" in answer


def test_incomplete_analysis_still_names_every_recognized_task() -> None:
    analysis = _analysis(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        issues=[_issue()],
    )
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "已识别的任务包括" in answer
    assert "无人机物流配送" in answer
    assert "公安部门无人机巡检任务" in answer


def test_coordination_suggestions_are_conversational_and_do_not_leak_requirement_ids() -> None:
    analysis = _analysis(
        issues=[_issue()],
        suggestions=[_suggestion(f"需求 {DRAFT_A} 缺少关键信息，请补充后重新提交分析。")],
    )
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "【建议下一步】" not in answer
    assert DRAFT_A not in answer
    assert "低空经济管理部门无人机物流配送任务" in answer
    assert "公安部门、交通部门" in answer


def test_no_internal_usage_metadata_in_answer() -> None:
    analysis = _analysis(relations=[_relation()])
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert "tool_call_count" not in answer
    assert "tool_calls_used" not in answer
    assert "usage" not in answer


def test_answer_stays_within_schema_limit() -> None:
    relations = [
        _relation(
            relation_type=rt,
            explanation=(
                f"需求 {DRAFT_A} 与需求 {DRAFT_B} 在{rt}方面存在冲突，需要进一步核实具体影响范围。"
            ),
        )
        for rt in ("temporal_conflict", "spatial_conflict", "resource_conflict")
    ]
    issues = [_issue(), _issue(), _issue()]
    analysis = _analysis(relations=relations, issues=issues)
    answer = GENERATOR.generate("analyze", _pipeline(analysis=analysis))

    assert len(answer) <= 8000
