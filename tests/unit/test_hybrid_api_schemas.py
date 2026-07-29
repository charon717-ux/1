"""Unit tests for the hybrid conflict analysis API schemas.

Covers strictness (extra="forbid"), id normalization, budget ranges and the
truthfulness constraints on usage/cost fields.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.hybrid_api import (
    HybridAnalysisUsage,
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.semantic_conflict import FinalStatus

VALID_ID = "00000000-0000-0000-0000-000000000001"
OTHER_ID = "00000000-0000-0000-0000-000000000002"


# --------------------------------------------------------------------------- #
# request strictness
# --------------------------------------------------------------------------- #
def test_request_defaults_are_conservative() -> None:
    request = HybridConflictAnalysisRequest(requirement_ids=[VALID_ID])
    assert request.enable_semantic_analysis is False
    assert request.enable_policy_evidence is False
    assert request.require_human_confirmation is True
    assert request.include_information_gaps is True
    assert request.max_llm_calls is None
    assert request.max_tool_calls is None
    assert request.max_workflow_steps is None


def test_request_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(
            requirement_ids=[VALID_ID],
            provider="openai",  # type: ignore[call-arg]
        )


def test_request_rejects_api_key_style_fields() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(
            requirement_ids=[VALID_ID],
            api_key="sk-should-never-be-here",  # type: ignore[call-arg]
        )


def test_request_rejects_empty_id_list() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[])


def test_request_rejects_blank_ids() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=["   "])


def test_request_strips_whitespace_from_ids() -> None:
    request = HybridConflictAnalysisRequest(requirement_ids=[f"  {VALID_ID}  "])
    assert request.requirement_ids == [VALID_ID]


def test_request_rejects_duplicate_ids_instead_of_silently_deduplicating() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[VALID_ID, VALID_ID])


def test_request_rejects_duplicates_created_by_stripping() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[VALID_ID, f" {VALID_ID} "])


def test_request_rejects_overlong_id() -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=["x" * 200])


def test_request_rejects_more_than_50_ids() -> None:
    ids = [f"00000000-0000-0000-0000-{index:012d}" for index in range(51)]
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=ids)


def test_request_accepts_single_requirement() -> None:
    request = HybridConflictAnalysisRequest(requirement_ids=[VALID_ID])
    assert request.requirement_ids == [VALID_ID]


# --------------------------------------------------------------------------- #
# budget ranges — client budgets can only shrink the server caps
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value", [-1, 4, 100])
def test_request_rejects_llm_budget_outside_0_to_3(value: int) -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[VALID_ID], max_llm_calls=value)


@pytest.mark.parametrize("value", [-1, 7, 100])
def test_request_rejects_tool_budget_outside_0_to_6(value: int) -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[VALID_ID], max_tool_calls=value)


@pytest.mark.parametrize("value", [0, 9])
def test_request_rejects_step_budget_outside_1_to_8(value: int) -> None:
    with pytest.raises(ValidationError):
        HybridConflictAnalysisRequest(requirement_ids=[VALID_ID], max_workflow_steps=value)


def test_request_accepts_zero_budgets() -> None:
    request = HybridConflictAnalysisRequest(
        requirement_ids=[VALID_ID, OTHER_ID], max_llm_calls=0, max_tool_calls=0
    )
    assert request.max_llm_calls == 0
    assert request.max_tool_calls == 0


# --------------------------------------------------------------------------- #
# usage truthfulness
# --------------------------------------------------------------------------- #
def test_usage_defaults_to_unknown_not_fabricated() -> None:
    usage = HybridAnalysisUsage()
    assert usage.prompt_tokens is None
    assert usage.completion_tokens is None
    assert usage.total_tokens is None
    assert usage.estimated_cost is None
    assert usage.cost_currency is None
    assert usage.cost_is_estimate is False


def test_usage_clears_currency_without_a_cost_number() -> None:
    usage = HybridAnalysisUsage(cost_currency="USD", cost_is_estimate=True)
    assert usage.estimated_cost is None
    assert usage.cost_currency is None
    assert usage.cost_is_estimate is False


def test_usage_rejects_negative_values() -> None:
    with pytest.raises(ValidationError):
        HybridAnalysisUsage(llm_calls_used=-1)
    with pytest.raises(ValidationError):
        HybridAnalysisUsage(estimated_cost=-0.5)


# --------------------------------------------------------------------------- #
# response strictness
# --------------------------------------------------------------------------- #
def _minimal_response(**overrides: object) -> HybridConflictAnalysisResponse:
    values: dict[str, object] = {
        "analysis_id": "hyb-abc",
        "analyzed_at": datetime.now(UTC),
        "requirement_ids": [VALID_ID, OTHER_ID],
        "requirement_count": 2,
        "final_status": FinalStatus.COMPLETED,
        "usage": HybridAnalysisUsage(),
    }
    values.update(overrides)
    return HybridConflictAnalysisResponse(**values)  # type: ignore[arg-type]


def test_response_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        _minimal_response(system_prompt="leaked")


def test_response_completed_rejects_any_error_code() -> None:
    # COMPLETED must be null regardless of whether the code is "known".
    with pytest.raises(ValidationError):
        _minimal_response(final_status=FinalStatus.COMPLETED, error_code="WORKFLOW_TIMEOUT")
    with pytest.raises(ValidationError):
        _minimal_response(final_status=FinalStatus.COMPLETED, error_code="SOME_RANDOM_CODE")


def test_response_failed_requires_non_empty_error_code() -> None:
    with pytest.raises(ValidationError):
        _minimal_response(final_status=FinalStatus.FAILED, error_code=None)
    with pytest.raises(ValidationError):
        _minimal_response(final_status=FinalStatus.FAILED, error_code="")


def test_response_allows_error_code_when_failed() -> None:
    response = _minimal_response(final_status=FinalStatus.FAILED, error_code="WORKFLOW_TIMEOUT")
    assert response.error_code == "WORKFLOW_TIMEOUT"
    assert response.final_status is FinalStatus.FAILED


def test_response_waiting_for_human_allows_known_reason_codes() -> None:
    for code in ("LLM_CALL_BUDGET_EXHAUSTED", "TOOL_EXECUTION_FAILED"):
        response = _minimal_response(final_status=FinalStatus.WAITING_FOR_HUMAN, error_code=code)
        assert response.error_code == code
        assert response.final_status is FinalStatus.WAITING_FOR_HUMAN


def test_response_needs_more_information_allows_known_reason_code() -> None:
    response = _minimal_response(
        final_status=FinalStatus.NEEDS_MORE_INFORMATION,
        error_code="POLICY_EVIDENCE_INSUFFICIENT",
    )
    assert response.error_code == "POLICY_EVIDENCE_INSUFFICIENT"
    assert response.final_status is FinalStatus.NEEDS_MORE_INFORMATION


def test_response_manual_intervention_allows_injection_code() -> None:
    response = _minimal_response(
        final_status=FinalStatus.MANUAL_INTERVENTION_REQUIRED,
        error_code="PROMPT_INJECTION_SIGNAL_DETECTED",
    )
    assert response.error_code == "PROMPT_INJECTION_SIGNAL_DETECTED"
    assert response.final_status is FinalStatus.MANUAL_INTERVENTION_REQUIRED


def test_response_non_failed_rejects_unknown_reason_code() -> None:
    # A generic catch-all / arbitrary string is never allowed on non-failed states.
    with pytest.raises(ValidationError):
        _minimal_response(final_status=FinalStatus.WAITING_FOR_HUMAN, error_code="UNKNOWN_ERROR")
    with pytest.raises(ValidationError):
        _minimal_response(
            final_status=FinalStatus.MANUAL_INTERVENTION_REQUIRED,
            error_code="GENERIC_FAILURE",
        )
