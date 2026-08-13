"""Unit tests for GroundingValidator — post-generation safety checks (F2.8.1)."""

from __future__ import annotations

from app.schemas.answer_context import (
    AnswerContext,
    ConflictSummary,
    PolicyEvidenceSummary,
    RequirementSummary,
)
from app.services.grounding_validator import GroundingValidator

VALIDATOR = GroundingValidator()


def _empty_context(*, status: str = "分析完成，已形成判断结论") -> AnswerContext:
    return AnswerContext(
        current_user_message="请分析",
        conclusion_status=status,
        requirement_summaries=[
            RequirementSummary(
                title="任务一「物流配送」",
                actor="物流部门",
                active_constraints=["每日30架次"],
                status="active",
            ),
            RequirementSummary(
                title="任务二「公安巡检」",
                actor="公安部门",
                active_constraints=["避开人口密集区"],
                status="active",
            ),
        ],
    )


def _context_with_conflict(
    severity: str = "medium",
    evidence: list[PolicyEvidenceSummary] | None = None,
) -> AnswerContext:
    return AnswerContext(
        current_user_message="请分析",
        conclusion_status="分析完成，已形成判断结论",
        requirement_summaries=[
            RequirementSummary(
                title="任务一「物流配送」",
                actor="物流部门",
                active_constraints=[],
                status="active",
            ),
            RequirementSummary(
                title="任务二「公安巡检」",
                actor="公安部门",
                active_constraints=[],
                status="active",
            ),
        ],
        conflict_summaries=[
            ConflictSummary(
                left="任务一「物流配送」",
                right="任务二「公安巡检」",
                relation_type="时间安排冲突",
                severity=severity,
                reason="时间窗口重叠",
                confidence="高",
                confirmed=True,
            ),
        ],
        policy_evidence=evidence or [],
    )


# --------------------------------------------------------------------------- #
# UUID leak detection
# --------------------------------------------------------------------------- #


def test_rejects_uuid_in_answer() -> None:
    answer = "根据分析结果，需求 12345678-abcd-4ef0-1234-567890abcdef 存在冲突。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed
    assert any("UUID" in f for f in result.failures)


def test_accepts_normal_answer_without_uuid() -> None:
    answer = "目前这两项任务之间没有发现确定性冲突。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert result.passed


def test_rejects_invented_pending_item_when_structured_issue_count_is_zero() -> None:
    context = _empty_context()
    context.total_issue_count = 0
    context.conversation_intent = "analysis"

    result = VALIDATOR.validate(
        "语义分析因信息或证据不足未能给出结论，请补充材料后再处理。",
        context,
    )

    assert not result.passed
    assert any("待确认" in failure or "issue" in failure.lower() for failure in result.failures)


def test_zero_issue_validator_allows_uniform_manual_review_disclaimer() -> None:
    context = _empty_context()
    context.total_issue_count = 0
    context.conversation_intent = "analysis"

    result = VALIDATOR.validate(
        "当前未检出明确冲突。关键结论仍需人工复核，不代表真实空域判断或飞行审批。",
        context,
    )

    assert result.passed


# --------------------------------------------------------------------------- #
# Internal ID / debug field detection
# --------------------------------------------------------------------------- #


def test_rejects_internal_trace_id() -> None:
    answer = "根据 trace_id 为 abc123 的记录，该任务已完成分析。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed


def test_rejects_schema_name_leak() -> None:
    # The answer leaks an internal class name — should be rejected.
    answer = "The system uses HybridConflictAnalysisResponse to return results."
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed
    assert any(
        "debug" in f.lower() or "schema" in f.lower() or "trace" in f.lower()
        for f in result.failures
    )


# --------------------------------------------------------------------------- #
# Policy evidence = [] regression
# --------------------------------------------------------------------------- #


def test_rejects_policy_article_when_no_evidence() -> None:
    answer = "根据《低空空域管理条例》第12条，该飞行方案需要审批。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed
    assert any("条款" in f or "policy" in f.lower() for f in result.failures)


def test_rejects_policy_page_when_no_evidence() -> None:
    answer = "参照《无人机管理办法》第45页的规定。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed


def test_allows_negative_policy_statement_when_no_evidence() -> None:
    answer = "当前检索结果中没有找到能够直接支持这一判断的明确政策依据。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert result.passed


def test_allows_honest_no_evidence_statement_with_doc_name() -> None:
    """The model may say '没有找到《XXX》的依据' — this is NOT fabrication."""
    answer = "目前未检索到《低空空域管理条例》中与此直接相关的条款，无法作为确定性政策依据。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert result.passed


# --------------------------------------------------------------------------- #
# Policy citation consistency when evidence IS present
# --------------------------------------------------------------------------- #


def test_rejects_fabricated_policy_document() -> None:
    evidence = [
        PolicyEvidenceSummary(
            document_title="济南市低空经济管理办法",
            jurisdiction="济南",
            locator="第3页",
            excerpt_summary="...",
            supports="supported",
        ),
    ]
    ctx = _context_with_conflict(evidence=evidence)
    answer = "根据《山东省无人机管理条例》第5条，该飞行需要审批。"
    result = VALIDATOR.validate(answer, ctx)
    assert not result.passed
    assert any("不存在" in f or "fabricated" in f.lower() for f in result.failures)


def test_accepts_known_policy_document() -> None:
    evidence = [
        PolicyEvidenceSummary(
            document_title="济南市低空经济管理办法",
            jurisdiction="济南",
            locator="第3页",
            excerpt_summary="...",
            supports="supported",
        ),
    ]
    ctx = _context_with_conflict(evidence=evidence)
    answer = "根据《济南市低空经济管理办法》，该安排有政策支持。"
    result = VALIDATOR.validate(answer, ctx)
    assert result.passed


# --------------------------------------------------------------------------- #
# Forbidden approval language
# --------------------------------------------------------------------------- #


def test_rejects_approval_language() -> None:
    answer = "该飞行方案已批准，可以直接运行。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed


# --------------------------------------------------------------------------- #
# Requirement display-name consistency
# --------------------------------------------------------------------------- #


def test_rejects_fabricated_requirement_name() -> None:
    answer = "任务三「消防救援」与任务一「物流配送」存在资源冲突。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert not result.passed
    assert any("需求名称" in f or "requirement" in f.lower() for f in result.failures)


def test_accepts_known_requirement_names() -> None:
    answer = "任务一「物流配送」与任务二「公安巡检」在时间安排上存在需要关注的协调问题。"
    result = VALIDATOR.validate(answer, _empty_context())
    assert result.passed


# --------------------------------------------------------------------------- #
# Severity upgrade detection
# --------------------------------------------------------------------------- #


def test_rejects_severity_upgrade_to_critical() -> None:
    ctx = _context_with_conflict(severity="medium")
    answer = "这两项任务之间存在严重冲突，需要立即处理。"
    result = VALIDATOR.validate(answer, ctx)
    assert not result.passed


def test_accepts_consistent_severity() -> None:
    ctx = _context_with_conflict(severity="high")
    answer = "两项任务之间存在高优先级的时间冲突，需要关注协调方案。"
    result = VALIDATOR.validate(answer, ctx)
    assert result.passed


# --------------------------------------------------------------------------- #
# Empty answer rejection
# --------------------------------------------------------------------------- #


def test_rejects_empty_answer() -> None:
    result = VALIDATOR.validate("", _empty_context())
    assert not result.passed


def test_rejects_whitespace_answer() -> None:
    result = VALIDATOR.validate("   \n  ", _empty_context())
    assert not result.passed
