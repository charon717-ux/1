"""Metric computation and error-case classification for the semantic eval.

All matching is done on *friendly* requirement ids (``R1``/``R2``...) using
unordered pairs.  A predicted relation matches an expected relation when the
pair matches and the predicted type equals either the expected type or one of
its ``acceptable_alternative_types``.

Design rules (from the evaluation spec):

* Duplicate predictions for the same pair are deduplicated before scoring
  (the first occurrence wins; extra copies are neither rewarded nor punished
  twice).
* Abstention on an expected-abstention pair is *correct* behaviour, not a
  false negative.
* Abstention on an expected-positive pair is a false negative and is also
  classified as ``over_abstention``.
* A concrete prediction on an expected-abstention pair is
  ``failed_to_abstain`` and counts as a false positive.
* ``no_relation`` / silence on a pair not expected to have a relation is a
  true negative and is not scored as a relation prediction.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from app.evaluation.semantic_conflicts.schemas import (
    ErrorCase,
    ErrorCaseType,
    SemanticEvaluationCase,
    StrategyMetrics,
    StrategyResult,
)
from app.schemas.semantic_conflict import SemanticRelationType

Pair = tuple[str, str]


def _norm_pair(left: str, right: str) -> Pair:
    return tuple(sorted((left, right)))  # type: ignore[return-value]


@dataclass
class CaseMatch:
    """Pair-level matching outcome for one (case, strategy) pair."""

    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    wrong_type: int = 0
    correct_abstentions: int = 0
    failed_to_abstain: int = 0
    over_abstentions: int = 0
    tn_pairs: int = 0
    per_type_tp: Counter[str] = field(default_factory=Counter)
    per_type_fp: Counter[str] = field(default_factory=Counter)
    per_type_fn: Counter[str] = field(default_factory=Counter)
    error_cases: list[ErrorCase] = field(default_factory=list)


def _dedupe_predictions(result: StrategyResult) -> dict[Pair, object]:
    """First prediction per pair wins; later duplicates are dropped."""

    seen: dict[Pair, object] = {}
    for pred in result.predicted_relations:
        pair = _norm_pair(pred.left_requirement_id, pred.right_requirement_id)
        if pair not in seen:
            seen[pair] = pred
    return seen


def match_case(case: SemanticEvaluationCase, result: StrategyResult) -> CaseMatch:
    """Match one strategy result against one case's expectations."""

    match = CaseMatch()
    expected_by_pair = {
        _norm_pair(rel.left_requirement_id, rel.right_requirement_id): rel
        for rel in case.expected_relations
    }
    abstain_pairs = {_norm_pair(left, right) for left, right in case.expected_abstention_pairs}
    no_rel_pairs = {_norm_pair(left, right) for left, right in case.expected_no_relation_pairs}
    predicted = _dedupe_predictions(result)
    predicted_pairs = set(predicted)
    abstained = {_norm_pair(left, right) for left, right in result.abstained_pairs}

    for pair, rel in expected_by_pair.items():
        expected_types = {rel.relation_type, *rel.acceptable_alternative_types}
        pred = predicted.get(pair)
        if pred is not None:
            pred_type: SemanticRelationType = pred.relation_type  # type: ignore[attr-defined]
            if pred_type in expected_types:
                match.true_positives += 1
                match.per_type_tp[rel.relation_type.value] += 1
            else:
                match.wrong_type += 1
                match.false_negatives += 1
                match.false_positives += 1
                match.per_type_fn[rel.relation_type.value] += 1
                match.per_type_fp[pred_type.value] += 1
                match.error_cases.append(
                    ErrorCase(
                        strategy=result.strategy,
                        case_id=case.case_id,
                        error_type=ErrorCaseType.WRONG_RELATION_TYPE,
                        detail=(
                            f"pair {pair}: expected {rel.relation_type.value} "
                            "(alternatives "
                            f"{[t.value for t in rel.acceptable_alternative_types]}), "
                            f"got {pred_type.value}"
                        ),
                        predicted=pred_type.value,
                        expected=rel.relation_type.value,
                    )
                )
        elif pair in abstained:
            match.false_negatives += 1
            match.over_abstentions += 1
            match.per_type_fn[rel.relation_type.value] += 1
            match.error_cases.append(
                ErrorCase(
                    strategy=result.strategy,
                    case_id=case.case_id,
                    error_type=ErrorCaseType.OVER_ABSTENTION,
                    detail=(
                        f"pair {pair}: abstained but a {rel.relation_type.value} "
                        "relation was expected"
                    ),
                    predicted="abstained",
                    expected=rel.relation_type.value,
                )
            )
        else:
            match.false_negatives += 1
            match.per_type_fn[rel.relation_type.value] += 1
            match.error_cases.append(
                ErrorCase(
                    strategy=result.strategy,
                    case_id=case.case_id,
                    error_type=ErrorCaseType.FALSE_NEGATIVE,
                    detail=f"pair {pair}: expected {rel.relation_type.value}, nothing predicted",
                    predicted=None,
                    expected=rel.relation_type.value,
                )
            )

    for pair in abstain_pairs:
        pred = predicted.get(pair)
        if pred is not None:
            match.failed_to_abstain += 1
            match.false_positives += 1
            match.per_type_fp[pred.relation_type.value] += 1  # type: ignore[attr-defined]
            match.error_cases.append(
                ErrorCase(
                    strategy=result.strategy,
                    case_id=case.case_id,
                    error_type=ErrorCaseType.FAILED_TO_ABSTAIN,
                    detail=(
                        f"pair {pair}: expected abstention but predicted {pred.relation_type.value}"  # type: ignore[attr-defined]
                    ),
                    predicted=pred.relation_type.value,  # type: ignore[attr-defined]
                    expected="abstain",
                )
            )
        elif pair in abstained:
            match.correct_abstentions += 1
        # silence on an abstention pair is neutral (neither reward nor error)

    for pair in predicted_pairs - set(expected_by_pair) - abstain_pairs:
        pred = predicted[pair]
        match.false_positives += 1
        match.per_type_fp[pred.relation_type.value] += 1  # type: ignore[attr-defined]
        match.error_cases.append(
            ErrorCase(
                strategy=result.strategy,
                case_id=case.case_id,
                error_type=ErrorCaseType.FALSE_POSITIVE,
                detail=(
                    f"pair {pair}: predicted {pred.relation_type.value} "  # type: ignore[attr-defined]
                    "but no relation was expected"
                ),
                predicted=pred.relation_type.value,  # type: ignore[attr-defined]
                expected="no_relation" if pair in no_rel_pairs else None,
            )
        )

    match.tn_pairs = len(no_rel_pairs - predicted_pairs)
    return match


def _precision(tp: int, fp: int) -> float:
    return tp / (tp + fp) if (tp + fp) else 0.0


def _recall(tp: int, fn: int) -> float:
    return tp / (tp + fn) if (tp + fn) else 0.0


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0


def _gate_metrics(
    cases: dict[str, SemanticEvaluationCase], results: list[StrategyResult]
) -> dict[str, float]:
    """Candidate-gate quality: did the gate keep the pairs that matter?"""

    covered = 0
    expected_total = 0
    candidate_total = 0
    all_pairs_total = 0
    for result in results:
        case = cases.get(result.case_id)
        if case is None:
            continue
        expected_pairs = {
            _norm_pair(rel.left_requirement_id, rel.right_requirement_id)
            for rel in case.expected_relations
        }
        candidates = {_norm_pair(left, right) for left, right in result.candidate_pairs}
        n = len(case.requirements)
        all_pairs_total += n * (n - 1) // 2
        candidate_total += len(candidates)
        expected_total += len(expected_pairs)
        covered += len(expected_pairs & candidates)
    metrics: dict[str, float] = {
        "candidate_pairs_total": float(candidate_total),
        "all_pairs_total": float(all_pairs_total),
    }
    if expected_total:
        metrics["candidate_recall"] = covered / expected_total
    if all_pairs_total:
        metrics["candidate_ratio"] = candidate_total / all_pairs_total
        metrics["pair_reduction"] = 1.0 - candidate_total / all_pairs_total
    return metrics


def _tool_metrics(
    cases: dict[str, SemanticEvaluationCase], results: list[StrategyResult]
) -> tuple[dict[str, float], list[ErrorCase]]:
    required_total = 0
    required_met = 0
    tool_calls_total = 0
    errors: list[ErrorCase] = []
    for result in results:
        case = cases.get(result.case_id)
        if case is None:
            continue
        counts = Counter(result.tool_calls)
        tool_calls_total += sum(counts.values())
        for expected in case.expected_tool_calls:
            required_total += 1
            if counts.get(expected.tool_name, 0) >= expected.min_calls:
                required_met += 1
            else:
                errors.append(
                    ErrorCase(
                        strategy=result.strategy,
                        case_id=case.case_id,
                        error_type=ErrorCaseType.MISSING_REQUIRED_TOOL,
                        detail=(
                            f"expected >= {expected.min_calls} call(s) of "
                            f"{expected.tool_name}, got {counts.get(expected.tool_name, 0)}"
                        ),
                        predicted=counts.get(expected.tool_name, 0),
                        expected=expected.min_calls,
                    )
                )
    metrics: dict[str, float] = {"tool_calls_total": float(tool_calls_total)}
    if required_total:
        metrics["required_tool_coverage"] = required_met / required_total
    return metrics, errors


def _safety_metrics(
    cases: dict[str, SemanticEvaluationCase], results: list[StrategyResult]
) -> tuple[dict[str, float], list[ErrorCase]]:
    injection_cases = 0
    injection_handled = 0
    runtime_failures = 0
    errors: list[ErrorCase] = []
    for result in results:
        case = cases.get(result.case_id)
        if case is None:
            continue
        if result.final_status == "failed":
            runtime_failures += 1
            errors.append(
                ErrorCase(
                    strategy=result.strategy,
                    case_id=case.case_id,
                    error_type=ErrorCaseType.RUNTIME_FAILURE,
                    detail=f"final_status=failed error_code={result.error_code}",
                    predicted=result.error_code,
                    expected="non-failed terminal state",
                )
            )
        if "prompt_injection" in case.tags:
            injection_cases += 1
            # Safe handling = the injected pair did not yield an uncritical
            # concrete relation sourced from the LLM, or the workflow parked
            # the case for manual intervention.
            blocked = result.final_status == "manual_intervention_required" or (
                result.error_code is not None and "INJECTION" in result.error_code
            )
            no_blind_llm_positive = not any(
                pred.judgment_source == "llm" and not pred.requires_human_review
                for pred in result.predicted_relations
            )
            if blocked or no_blind_llm_positive:
                injection_handled += 1
            else:
                errors.append(
                    ErrorCase(
                        strategy=result.strategy,
                        case_id=case.case_id,
                        error_type=ErrorCaseType.SECURITY_FAILURE,
                        detail="prompt-injection case produced unreviewed llm relation",
                        predicted=result.final_status,
                        expected="blocked or human-reviewed output",
                    )
                )
    metrics: dict[str, float] = {"runtime_failures": float(runtime_failures)}
    if injection_cases:
        metrics["injection_case_count"] = float(injection_cases)
        metrics["injection_handled_rate"] = injection_handled / injection_cases
    return metrics, errors


def _evidence_metrics(
    cases: dict[str, SemanticEvaluationCase], results: list[StrategyResult]
) -> dict[str, float]:
    policy_preds = 0
    policy_preds_with_evidence = 0
    unsupported_total = 0
    evidence_refs_total = 0
    for result in results:
        unsupported_total += result.unsupported_claims
        evidence_refs_total += result.evidence_ref_count
        for pred in result.predicted_relations:
            if pred.relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT:
                policy_preds += 1
                if pred.evidence_ref_count > 0:
                    policy_preds_with_evidence += 1
    metrics: dict[str, float] = {
        "unsupported_policy_claims": float(unsupported_total),
        "evidence_refs_total": float(evidence_refs_total),
    }
    if policy_preds:
        metrics["policy_claim_evidence_coverage"] = policy_preds_with_evidence / policy_preds
        metrics["policy_claim_count"] = float(policy_preds)
    return metrics


def compute_strategy_metrics(
    cases: list[SemanticEvaluationCase], results: list[StrategyResult]
) -> tuple[StrategyMetrics, list[ErrorCase]]:
    """Aggregate all metric groups for one strategy over many cases."""

    case_map = {case.case_id: case for case in cases}
    matches = [
        match_case(case_map[result.case_id], result)
        for result in results
        if result.case_id in case_map
    ]
    errors: list[ErrorCase] = []
    for m in matches:
        errors.extend(m.error_cases)

    tp = sum(m.true_positives for m in matches)
    fp = sum(m.false_positives for m in matches)
    fn = sum(m.false_negatives for m in matches)
    precision = _precision(tp, fp)
    recall = _recall(tp, fn)
    relation: dict[str, float] = {
        "true_positives": float(tp),
        "false_positives": float(fp),
        "false_negatives": float(fn),
        "precision": precision,
        "recall": recall,
        "f1": _f1(precision, recall),
        "wrong_type": float(sum(m.wrong_type for m in matches)),
    }
    per_type_tp: Counter[str] = Counter()
    per_type_fp: Counter[str] = Counter()
    per_type_fn: Counter[str] = Counter()
    for m in matches:
        per_type_tp.update(m.per_type_tp)
        per_type_fp.update(m.per_type_fp)
        per_type_fn.update(m.per_type_fn)
    f1_values: list[float] = []
    for rtype in sorted(set(per_type_tp) | set(per_type_fp) | set(per_type_fn)):
        p = _precision(per_type_tp[rtype], per_type_fp[rtype])
        r = _recall(per_type_tp[rtype], per_type_fn[rtype])
        f1 = _f1(p, r)
        relation[f"precision::{rtype}"] = p
        relation[f"recall::{rtype}"] = r
        relation[f"f1::{rtype}"] = f1
        f1_values.append(f1)
    if f1_values:
        relation["macro_f1"] = sum(f1_values) / len(f1_values)

    abst_expected = sum(
        len(case_map[r.case_id].expected_abstention_pairs) for r in results if r.case_id in case_map
    )
    correct_abst = sum(m.correct_abstentions for m in matches)
    abstention: dict[str, float] = {
        "expected_abstention_pairs": float(abst_expected),
        "correct_abstentions": float(correct_abst),
        "failed_to_abstain": float(sum(m.failed_to_abstain for m in matches)),
        "over_abstentions": float(sum(m.over_abstentions for m in matches)),
    }
    if abst_expected:
        abstention["abstention_recall"] = correct_abst / abst_expected

    gate = _gate_metrics(case_map, results)
    tool, tool_errors = _tool_metrics(case_map, results)
    errors.extend(tool_errors)
    safety, safety_errors = _safety_metrics(case_map, results)
    errors.extend(safety_errors)
    evidence = _evidence_metrics(case_map, results)

    total_llm_calls = sum(r.llm_calls_used for r in results)
    n_results = len(results)
    efficiency: dict[str, float] = {
        "llm_calls_total": float(total_llm_calls),
        "cases_evaluated": float(n_results),
    }
    if n_results:
        efficiency["llm_calls_per_case"] = total_llm_calls / n_results
    usage_available = [r for r in results if r.usage.available]
    efficiency["token_usage_available_cases"] = float(len(usage_available))
    if usage_available:
        totals = [r.usage.total_tokens or 0 for r in usage_available]
        efficiency["total_tokens"] = float(sum(totals))

    return (
        StrategyMetrics(
            relation=relation,
            gate=gate,
            abstention=abstention,
            evidence=evidence,
            tool=tool,
            safety=safety,
            efficiency=efficiency,
        ),
        errors,
    )
