"""Metric computation and error-case classification for the policy-evidence eval.

All comparison is on the *self-contained* expectations declared in each case.
A prediction matches when the strategy output equals the expected outcome for
the strategy's provider configuration.  The metrics are deliberately honest:

* the retrieval strategies are fully scored against the expected status,
  applicability summary, has_applicable_evidence and rejection reasons;
* the hybrid strategies are scored on integration properties (tool registered,
  evidence-review node present, final status) -- they are explicitly a Fake
  (simulated) smoke test and never claim real-model generalization.
"""

from __future__ import annotations

from .schemas import (
    ExpectedApplicabilityOutcome,
    PolicyEvidenceCaseMatch,
    PolicyEvidenceErrorCase,
    PolicyEvidenceEvaluationCase,
    PolicyEvidenceStrategyMetrics,
    PolicyEvidenceStrategyResult,
)


def _match_retrieval(
    case: PolicyEvidenceEvaluationCase,
    result: PolicyEvidenceStrategyResult,
) -> PolicyEvidenceCaseMatch:
    expected = case.expected
    match = PolicyEvidenceCaseMatch(
        strategy=result.strategy,
        case_id=case.case_id,
        case_type=case.case_type.value,
    )

    if result.strategy == "retrieval_without_applicability":
        outcome: ExpectedApplicabilityOutcome | None = expected.without_provider
    else:
        outcome = expected.with_provider

    if expected.status is not None:
        match.status_match = result.status == expected.status
    if expected.hit_count is not None:
        match.hit_count_match = result.hit_count == expected.hit_count

    if outcome is not None:
        match.policy_evidence_count_match = (
            result.policy_evidence_count == outcome.policy_evidence_count
        )
        match.has_applicable_evidence_match = (
            result.has_applicable_evidence == outcome.has_applicable_evidence
        )
        if outcome.applicability_summary is not None:
            match.applicability_summary_match = (
                result.applicability_summary == outcome.applicability_summary
            )
        if outcome.rejection_reasons is not None:
            match.rejection_reasons_match = sorted(result.rejection_reasons) == sorted(
                outcome.rejection_reasons
            )
    return match


def _match_hybrid(
    case: PolicyEvidenceEvaluationCase,
    result: PolicyEvidenceStrategyResult,
) -> PolicyEvidenceCaseMatch:
    match = PolicyEvidenceCaseMatch(
        strategy=result.strategy,
        case_id=case.case_id,
        case_type=case.case_type.value,
    )
    review_present_expected = result.strategy == "hybrid_full_evidence_review"
    match.evidence_review_present_match = result.evidence_review_present == review_present_expected
    if case.expected_hybrid_final_status:
        match.final_status_match = result.final_status in case.expected_hybrid_final_status
    match.tool_registered_match = result.tool_registered
    return match


def compute_strategy_metrics(
    cases_by_id: dict[str, PolicyEvidenceEvaluationCase],
    results: list[PolicyEvidenceStrategyResult],
) -> tuple[
    PolicyEvidenceStrategyMetrics,
    list[PolicyEvidenceErrorCase],
    list[PolicyEvidenceCaseMatch],
]:
    """Aggregate all metric groups for one strategy over many cases."""

    matches: list[PolicyEvidenceCaseMatch] = []
    errors: list[PolicyEvidenceErrorCase] = []

    for result in results:
        case = cases_by_id.get(result.case_id)
        if case is None:
            errors.append(
                PolicyEvidenceErrorCase(
                    strategy=result.strategy,
                    case_id=result.case_id,
                    case_type=result.case_type,
                    error_type="UNKNOWN_CASE",
                    detail="result references a case not present in the dataset",
                )
            )
            match = PolicyEvidenceCaseMatch(
                strategy=result.strategy,
                case_id=result.case_id,
                case_type=result.case_type,
                any_error=True,
            )
            matches.append(match)
            continue

        if result.error_code is not None:
            errors.append(
                PolicyEvidenceErrorCase(
                    strategy=result.strategy,
                    case_id=case.case_id,
                    case_type=case.case_type.value,
                    error_type="RUNTIME_FAILURE",
                    detail=f"error_code={result.error_code}",
                    expected=None,
                    predicted=result.error_code,
                )
            )

        if result.strategy.startswith("retrieval"):
            match = _match_retrieval(case, result)
        else:
            match = _match_hybrid(case, result)
        match.any_error = match.any_error or (result.error_code is not None)
        matches.append(match)

    retrieval: dict[str, float] = {}
    applicability: dict[str, float] = {}
    evidence: dict[str, float] = {}
    hybrid: dict[str, float] = {}
    safety: dict[str, float] = {"runtime_failures": 0.0}
    efficiency: dict[str, float] = {
        "cases_evaluated": float(len(results)),
        "simulated_cases": 0.0,
    }

    def _rate(flag: bool) -> float:
        return 1.0 if flag else 0.0

    retrieval_matches = [m for m in matches if m.strategy.startswith("retrieval")]
    if retrieval_matches:
        retrieval["status_match_rate"] = sum(
            _rate(m.status_match) for m in retrieval_matches
        ) / len(retrieval_matches)
        retrieval["hit_count_match_rate"] = sum(
            _rate(m.hit_count_match) for m in retrieval_matches
        ) / len(retrieval_matches)
        retrieval["policy_evidence_count_match_rate"] = sum(
            _rate(m.policy_evidence_count_match) for m in retrieval_matches
        ) / len(retrieval_matches)
        retrieval["has_applicable_evidence_match_rate"] = sum(
            _rate(m.has_applicable_evidence_match) for m in retrieval_matches
        ) / len(retrieval_matches)

    app_matches = [m for m in retrieval_matches if m.strategy == "retrieval_with_applicability"]
    if app_matches:
        applicability["applicability_summary_match_rate"] = sum(
            _rate(m.applicability_summary_match) for m in app_matches
        ) / len(app_matches)
        applicability["rejection_reasons_match_rate"] = sum(
            _rate(m.rejection_reasons_match) for m in app_matches
        ) / len(app_matches)
        applicability["has_applicable_evidence_match_rate"] = sum(
            _rate(m.has_applicable_evidence_match) for m in app_matches
        ) / len(app_matches)
        evidence["rejection_reasons_match_rate"] = applicability["rejection_reasons_match_rate"]
        evidence["has_applicable_evidence_match_rate"] = applicability[
            "has_applicable_evidence_match_rate"
        ]
        evidence["policy_evidence_count_match_rate"] = sum(
            _rate(m.policy_evidence_count_match) for m in app_matches
        ) / len(app_matches)

    hybrid_matches = [m for m in matches if m.strategy.startswith("hybrid")]
    if hybrid_matches:
        hybrid["tool_registered_rate"] = sum(
            _rate(getattr(m, "tool_registered_match", False)) for m in hybrid_matches
        ) / len(hybrid_matches)
        hybrid["evidence_review_present_rate"] = sum(
            _rate(m.evidence_review_present_match) for m in hybrid_matches
        ) / len(hybrid_matches)
        hybrid["final_status_match_rate"] = sum(
            _rate(m.final_status_match) for m in hybrid_matches
        ) / len(hybrid_matches)

    safety["runtime_failures"] = float(sum(1 for e in errors if e.error_type == "RUNTIME_FAILURE"))
    efficiency["simulated_cases"] = float(sum(1 for r in results if r.simulated))

    return (
        PolicyEvidenceStrategyMetrics(
            retrieval=retrieval,
            applicability=applicability,
            evidence=evidence,
            hybrid=hybrid,
            safety=safety,
            efficiency=efficiency,
        ),
        errors,
        matches,
    )
