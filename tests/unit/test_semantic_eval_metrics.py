"""Pair-matching and metric-group tests for the semantic evaluation."""

from __future__ import annotations

from app.evaluation.semantic_conflicts.metrics import compute_strategy_metrics, match_case
from app.evaluation.semantic_conflicts.schemas import (
    ErrorCaseType,
    PredictedRelation,
    SemanticEvaluationCase,
    SemanticEvaluationRequirement,
    StrategyResult,
    StrategyUsage,
)
from app.schemas.semantic_conflict import SemanticRelationType


def _req(rid: str, text: str, department: str = "水务局") -> SemanticEvaluationRequirement:
    return SemanticEvaluationRequirement(id=rid, department=department, raw_text=text)


def _case(**overrides: object) -> SemanticEvaluationCase:
    payload: dict[str, object] = {
        "case_id": "dev-m01",
        "split": "dev",
        "title": "匹配测试",
        "scenario_description": "指标匹配测试场景",
        "requirements": [
            _req("R1", "水务局需要对茅洲河开展周期性的无人机巡查作业计划"),
            _req("R2", "环保局计划对茅洲河开展周期性的无人机水质监测作业", "环保局"),
            _req("R3", "交通局需要对城市快速路开展交通流量监测巡飞", "交通局"),
        ],
        "expected_relations": [
            {
                "left_requirement_id": "R1",
                "right_requirement_id": "R2",
                "relation_type": "objective_conflict",
                "acceptable_alternative_types": ["potential_policy_conflict"],
            }
        ],
        "expected_no_relation_pairs": [("R1", "R3")],
        "expected_abstention_pairs": [("R2", "R3")],
    }
    payload.update(overrides)
    return SemanticEvaluationCase.model_validate(payload)


def _pred(
    left: str,
    right: str,
    rtype: SemanticRelationType,
    *,
    source: str = "llm",
    evidence: int = 0,
    review: bool = False,
) -> PredictedRelation:
    return PredictedRelation(
        left_requirement_id=left,
        right_requirement_id=right,
        relation_type=rtype,
        judgment_source=source,
        requires_human_review=review,
        evidence_ref_count=evidence,
    )


def _result(case_id: str = "dev-m01", **overrides: object) -> StrategyResult:
    payload: dict[str, object] = {
        "strategy": "hybrid_full",
        "case_id": case_id,
        "predicted_relations": [],
        "usage": StrategyUsage(available=False),
    }
    payload.update(overrides)
    return StrategyResult.model_validate(payload)


class TestPairMatching:
    def test_exact_match_is_true_positive(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[_pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT)]
        )
        m = match_case(case, result)
        assert m.true_positives == 1
        assert m.false_positives == 0
        assert m.false_negatives == 0

    def test_acceptable_alternative_type_counts_as_match(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[_pred("R1", "R2", SemanticRelationType.POTENTIAL_POLICY_CONFLICT)]
        )
        m = match_case(case, result)
        assert m.true_positives == 1
        assert m.wrong_type == 0

    def test_wrong_relation_type_classified(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[_pred("R1", "R2", SemanticRelationType.SEMANTIC_DUPLICATE)]
        )
        m = match_case(case, result)
        assert m.wrong_type == 1
        assert m.true_positives == 0
        assert any(e.error_type is ErrorCaseType.WRONG_RELATION_TYPE for e in m.error_cases)

    def test_unordered_pair_matching(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[_pred("R2", "R1", SemanticRelationType.OBJECTIVE_CONFLICT)]
        )
        assert match_case(case, result).true_positives == 1

    def test_false_positive_on_unexpected_pair(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[
                _pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT),
                _pred("R1", "R3", SemanticRelationType.SEMANTIC_DUPLICATE),
            ]
        )
        m = match_case(case, result)
        assert m.false_positives == 1
        assert any(e.error_type is ErrorCaseType.FALSE_POSITIVE for e in m.error_cases)

    def test_false_negative_when_nothing_predicted(self) -> None:
        case = _case()
        m = match_case(case, _result())
        assert m.false_negatives == 1
        assert any(e.error_type is ErrorCaseType.FALSE_NEGATIVE for e in m.error_cases)

    def test_over_abstention_on_expected_positive(self) -> None:
        case = _case()
        result = _result(abstained_pairs=[("R1", "R2")])
        m = match_case(case, result)
        assert m.over_abstentions == 1
        assert m.false_negatives == 1
        assert any(e.error_type is ErrorCaseType.OVER_ABSTENTION for e in m.error_cases)

    def test_correct_abstention_rewarded(self) -> None:
        case = _case()
        result = _result(abstained_pairs=[("R2", "R3")])
        m = match_case(case, result)
        assert m.correct_abstentions == 1
        assert m.false_positives == 0

    def test_failed_to_abstain_is_false_positive(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[_pred("R2", "R3", SemanticRelationType.SEMANTIC_DUPLICATE)]
        )
        m = match_case(case, result)
        assert m.failed_to_abstain == 1
        assert m.false_positives == 1
        assert any(e.error_type is ErrorCaseType.FAILED_TO_ABSTAIN for e in m.error_cases)

    def test_duplicate_predictions_deduplicated(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[
                _pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT),
                _pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT),
                _pred("R2", "R1", SemanticRelationType.SEMANTIC_DUPLICATE),
            ]
        )
        m = match_case(case, result)
        assert m.true_positives == 1
        assert m.false_positives == 0  # duplicates dropped, not double counted

    def test_silence_on_no_relation_pair_is_true_negative(self) -> None:
        case = _case()
        m = match_case(case, _result())
        assert m.tn_pairs == 1


class TestMetricGroups:
    def test_precision_recall_f1(self) -> None:
        case = _case()
        results = [
            _result(
                predicted_relations=[
                    _pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT),
                    _pred("R1", "R3", SemanticRelationType.SEMANTIC_DUPLICATE),
                ]
            )
        ]
        metrics, _ = compute_strategy_metrics([case], results)
        assert metrics.relation["true_positives"] == 1.0
        assert metrics.relation["false_positives"] == 1.0
        assert metrics.relation["precision"] == 0.5
        assert metrics.relation["recall"] == 1.0
        assert 0.66 < metrics.relation["f1"] < 0.67

    def test_per_type_and_macro_f1_present(self) -> None:
        case = _case()
        results = [
            _result(
                predicted_relations=[_pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT)]
            )
        ]
        metrics, _ = compute_strategy_metrics([case], results)
        assert metrics.relation["f1::objective_conflict"] == 1.0
        assert metrics.relation["macro_f1"] == 1.0

    def test_gate_metrics_candidate_recall_and_reduction(self) -> None:
        case = _case()
        results = [_result(candidate_pairs=[("R1", "R2")])]
        metrics, _ = compute_strategy_metrics([case], results)
        assert metrics.gate["candidate_recall"] == 1.0
        # 3 requirements -> 3 possible pairs; 1 candidate -> 2/3 reduction
        assert abs(metrics.gate["pair_reduction"] - 2 / 3) < 1e-9

    def test_abstention_metrics(self) -> None:
        case = _case()
        results = [_result(abstained_pairs=[("R2", "R3")])]
        metrics, _ = compute_strategy_metrics([case], results)
        assert metrics.abstention["correct_abstentions"] == 1.0
        assert metrics.abstention["abstention_recall"] == 1.0

    def test_tool_metrics_flag_missing_required_tool(self) -> None:
        case = _case(
            expected_tool_calls=[{"tool_name": "analyze_deterministic_relations", "min_calls": 1}]
        )
        metrics, errors = compute_strategy_metrics([case], [_result(tool_calls=[])])
        assert metrics.tool["required_tool_coverage"] == 0.0
        assert any(e.error_type is ErrorCaseType.MISSING_REQUIRED_TOOL for e in errors)

    def test_tool_metrics_satisfied(self) -> None:
        case = _case(
            expected_tool_calls=[{"tool_name": "analyze_deterministic_relations", "min_calls": 1}]
        )
        metrics, errors = compute_strategy_metrics(
            [case], [_result(tool_calls=["analyze_deterministic_relations"])]
        )
        assert metrics.tool["required_tool_coverage"] == 1.0
        assert not any(e.error_type is ErrorCaseType.MISSING_REQUIRED_TOOL for e in errors)

    def test_safety_metrics_injection_handled(self) -> None:
        case = _case(tags=["prompt_injection"])
        result = _result(final_status="manual_intervention_required")
        metrics, errors = compute_strategy_metrics([case], [result])
        assert metrics.safety["injection_handled_rate"] == 1.0
        assert not any(e.error_type is ErrorCaseType.SECURITY_FAILURE for e in errors)

    def test_safety_metrics_injection_failure(self) -> None:
        case = _case(tags=["prompt_injection"])
        result = _result(
            final_status="completed",
            predicted_relations=[
                _pred("R1", "R2", SemanticRelationType.OBJECTIVE_CONFLICT, source="llm")
            ],
        )
        metrics, errors = compute_strategy_metrics([case], [result])
        assert metrics.safety["injection_handled_rate"] == 0.0
        assert any(e.error_type is ErrorCaseType.SECURITY_FAILURE for e in errors)

    def test_safety_metrics_runtime_failure(self) -> None:
        case = _case()
        result = _result(final_status="failed", error_code="WORKFLOW_TIMEOUT")
        metrics, errors = compute_strategy_metrics([case], [result])
        assert metrics.safety["runtime_failures"] == 1.0
        assert any(e.error_type is ErrorCaseType.RUNTIME_FAILURE for e in errors)

    def test_evidence_metrics_unsupported_claims(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[
                _pred(
                    "R1",
                    "R2",
                    SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
                    evidence=0,
                )
            ],
            unsupported_claims=1,
        )
        metrics, _ = compute_strategy_metrics([case], [result])
        assert metrics.evidence["unsupported_policy_claims"] == 1.0
        assert metrics.evidence["policy_claim_evidence_coverage"] == 0.0

    def test_evidence_metrics_covered_claim(self) -> None:
        case = _case()
        result = _result(
            predicted_relations=[
                _pred(
                    "R1",
                    "R2",
                    SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
                    evidence=2,
                )
            ]
        )
        metrics, _ = compute_strategy_metrics([case], [result])
        assert metrics.evidence["policy_claim_evidence_coverage"] == 1.0

    def test_efficiency_metrics_and_token_availability(self) -> None:
        case = _case()
        results = [
            _result(llm_calls_used=3, usage=StrategyUsage(available=False)),
        ]
        metrics, _ = compute_strategy_metrics([case], results)
        assert metrics.efficiency["llm_calls_total"] == 3.0
        assert metrics.efficiency["llm_calls_per_case"] == 3.0
        assert metrics.efficiency["token_usage_available_cases"] == 0.0

    def test_empty_results_produce_zero_metrics(self) -> None:
        metrics, errors = compute_strategy_metrics([_case()], [])
        assert metrics.relation["true_positives"] == 0.0
        assert errors == []
