"""Deterministic benchmark for the phase-2 conflict rule engine.

Runs the golden dataset (``data/eval/conflict_rules_v1.json``) through the
deterministic rule engine and dependency-graph builder, then computes
pair-level precision/recall, type/rule accuracy, negative-case false-positive
rate, dependency-edge metrics, cycle-detection accuracy, schema validity, and
latency. No LLM, no network — identical inputs yield identical metrics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.domain.conflict_rules import ENGINE_VERSION, build_default_engine
from app.domain.dependency_graph import build_dependency_graph
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import RelationType


class BenchmarkModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedRelation(BenchmarkModel):
    pair: list[str] = Field(min_length=2, max_length=2)
    relation_type: RelationType
    rule_id: str = Field(min_length=1, max_length=128)


class ExpectedDependencyEdge(BenchmarkModel):
    prerequisite_id: str = Field(min_length=1, max_length=128)
    dependent_id: str = Field(min_length=1, max_length=128)


class ConflictRuleCase(BenchmarkModel):
    case_id: str = Field(min_length=1, max_length=128)
    category: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)
    is_negative: bool = False
    requirements: list[NormalizedRequirement] = Field(min_length=2)
    expected_relations: list[ExpectedRelation] = Field(default_factory=list)
    expected_dependency_edges: list[ExpectedDependencyEdge] = Field(default_factory=list)
    expected_has_cycle: bool = False


class ConflictRuleDataset(BenchmarkModel):
    version: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=2000)
    data_classification: str = Field(min_length=1, max_length=64)
    cases: list[ConflictRuleCase] = Field(min_length=1)


class CaseResult(BenchmarkModel):
    case_id: str
    category: str
    is_negative: bool
    passed: bool
    predicted_relation_count: int
    expected_relation_count: int
    missing_relations: list[str] = Field(default_factory=list)
    unexpected_relations: list[str] = Field(default_factory=list)
    edge_mismatches: list[str] = Field(default_factory=list)
    cycle_expected: bool
    cycle_detected: bool
    schema_valid: bool
    latency_ms: float


class BenchmarkMetrics(BenchmarkModel):
    relation_pair_precision: float
    relation_pair_recall: float
    relation_pair_f1: float
    relation_type_accuracy: float
    rule_id_accuracy: float
    false_positive_rate_on_negative_cases: float
    dependency_edge_precision: float
    dependency_edge_recall: float
    dependency_edge_f1: float
    cycle_detection_accuracy: float
    schema_valid_rate: float
    average_latency_ms: float


class ConflictRulesBenchmarkReport(BenchmarkModel):
    run_id: str
    generated_at: datetime
    dataset_version: str
    engine_version: str
    total_cases: int
    negative_cases: int
    total_requirements: int
    passed_cases: int
    metrics: BenchmarkMetrics
    covered_rule_ids: list[str]
    case_results: list[CaseResult]


def load_conflict_rules_dataset(path: Path) -> ConflictRuleDataset:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return ConflictRuleDataset.model_validate(payload)


def _pair_key(left_id: str, right_id: str) -> tuple[str, str]:
    return (left_id, right_id) if left_id <= right_id else (right_id, left_id)


def _safe_ratio(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _round_trip_valid(model: BaseModel) -> bool:
    try:
        type(model).model_validate(model.model_dump(mode="json"))
    except Exception:  # noqa: BLE001 — schema validity check must not raise
        return False
    return True


def run_conflict_rules_benchmark(
    dataset: ConflictRuleDataset,
) -> ConflictRulesBenchmarkReport:
    engine = build_default_engine()

    pair_tp = pair_fp = pair_fn = 0
    matched_pairs = 0
    type_correct = 0
    rule_correct = 0
    edge_tp = edge_fp = edge_fn = 0
    cycle_correct = 0
    schema_valid_cases = 0
    negative_cases = 0
    negative_cases_with_relations = 0
    total_latency_ms = 0.0
    total_requirements = 0
    covered_rule_ids: set[str] = set()
    case_results: list[CaseResult] = []

    for case in dataset.cases:
        total_requirements += len(case.requirements)
        started = time.perf_counter()
        relations, issues = engine.analyze(list(case.requirements))
        node_ids = [item.requirement_id for item in case.requirements]
        graph = build_dependency_graph(node_ids, relations)
        latency_ms = (time.perf_counter() - started) * 1000.0
        total_latency_ms += latency_ms

        schema_valid = (
            all(_round_trip_valid(relation) for relation in relations)
            and all(_round_trip_valid(issue) for issue in issues)
            and _round_trip_valid(graph)
        )
        if schema_valid:
            schema_valid_cases += 1

        predicted_by_pair: dict[tuple[str, str], set[tuple[str, str]]] = {}
        for relation in relations:
            key = _pair_key(relation.requirement_ids[0], relation.requirement_ids[1])
            predicted_by_pair.setdefault(key, set()).add(
                (relation.relation_type.value, relation.rule_id)
            )
        expected_by_pair: dict[tuple[str, str], set[tuple[str, str]]] = {}
        for expected in case.expected_relations:
            key = _pair_key(expected.pair[0], expected.pair[1])
            expected_by_pair.setdefault(key, set()).add(
                (expected.relation_type.value, expected.rule_id)
            )
            covered_rule_ids.add(expected.rule_id)

        predicted_pairs = set(predicted_by_pair)
        expected_pairs = set(expected_by_pair)
        pair_tp += len(predicted_pairs & expected_pairs)
        pair_fp += len(predicted_pairs - expected_pairs)
        pair_fn += len(expected_pairs - predicted_pairs)

        for key in predicted_pairs & expected_pairs:
            matched_pairs += 1
            predicted_types = {item[0] for item in predicted_by_pair[key]}
            expected_types = {item[0] for item in expected_by_pair[key]}
            if predicted_types == expected_types:
                type_correct += 1
            predicted_rules = {item[1] for item in predicted_by_pair[key]}
            expected_rules = {item[1] for item in expected_by_pair[key]}
            if predicted_rules == expected_rules:
                rule_correct += 1

        predicted_edges = {(edge.prerequisite_id, edge.dependent_id) for edge in graph.edges}
        expected_edges = {
            (edge.prerequisite_id, edge.dependent_id) for edge in case.expected_dependency_edges
        }
        edge_tp += len(predicted_edges & expected_edges)
        edge_fp += len(predicted_edges - expected_edges)
        edge_fn += len(expected_edges - predicted_edges)

        cycle_detected = bool(graph.cycles)
        if cycle_detected == case.expected_has_cycle:
            cycle_correct += 1

        if case.is_negative:
            negative_cases += 1
            if relations:
                negative_cases_with_relations += 1

        missing = sorted(
            f"{key[0]}|{key[1]}|{item[0]}|{item[1]}"
            for key, items in expected_by_pair.items()
            for item in items
            if key not in predicted_by_pair or item not in predicted_by_pair[key]
        )
        unexpected = sorted(
            f"{key[0]}|{key[1]}|{item[0]}|{item[1]}"
            for key, items in predicted_by_pair.items()
            for item in items
            if key not in expected_by_pair or item not in expected_by_pair[key]
        )
        edge_mismatches = sorted(
            [f"missing:{pre}->{dep}" for pre, dep in expected_edges - predicted_edges]
            + [f"unexpected:{pre}->{dep}" for pre, dep in predicted_edges - expected_edges]
        )
        passed = (
            not missing
            and not unexpected
            and not edge_mismatches
            and cycle_detected == case.expected_has_cycle
            and schema_valid
        )
        case_results.append(
            CaseResult(
                case_id=case.case_id,
                category=case.category,
                is_negative=case.is_negative,
                passed=passed,
                predicted_relation_count=len(relations),
                expected_relation_count=len(case.expected_relations),
                missing_relations=missing,
                unexpected_relations=unexpected,
                edge_mismatches=edge_mismatches,
                cycle_expected=case.expected_has_cycle,
                cycle_detected=cycle_detected,
                schema_valid=schema_valid,
                latency_ms=round(latency_ms, 3),
            )
        )

    precision = _safe_ratio(pair_tp, pair_tp + pair_fp)
    recall = _safe_ratio(pair_tp, pair_tp + pair_fn)
    edge_precision = _safe_ratio(edge_tp, edge_tp + edge_fp)
    edge_recall = _safe_ratio(edge_tp, edge_tp + edge_fn)
    metrics = BenchmarkMetrics(
        relation_pair_precision=round(precision, 4),
        relation_pair_recall=round(recall, 4),
        relation_pair_f1=round(_f1(precision, recall), 4),
        relation_type_accuracy=round(_safe_ratio(type_correct, matched_pairs), 4),
        rule_id_accuracy=round(_safe_ratio(rule_correct, matched_pairs), 4),
        false_positive_rate_on_negative_cases=round(
            _safe_ratio(negative_cases_with_relations, negative_cases), 4
        ),
        dependency_edge_precision=round(edge_precision, 4),
        dependency_edge_recall=round(edge_recall, 4),
        dependency_edge_f1=round(_f1(edge_precision, edge_recall), 4),
        cycle_detection_accuracy=round(_safe_ratio(cycle_correct, len(dataset.cases)), 4),
        schema_valid_rate=round(_safe_ratio(schema_valid_cases, len(dataset.cases)), 4),
        average_latency_ms=round(_safe_ratio(total_latency_ms, len(dataset.cases)), 3),
    )

    run_digest = hashlib.sha256(
        f"{dataset.version}|{ENGINE_VERSION}|{len(dataset.cases)}".encode()
    ).hexdigest()[:16]
    return ConflictRulesBenchmarkReport(
        run_id=f"crb-{run_digest}",
        generated_at=datetime.now(UTC),
        dataset_version=dataset.version,
        engine_version=ENGINE_VERSION,
        total_cases=len(dataset.cases),
        negative_cases=negative_cases,
        total_requirements=total_requirements,
        passed_cases=sum(1 for result in case_results if result.passed),
        metrics=metrics,
        covered_rule_ids=sorted(covered_rule_ids),
        case_results=case_results,
    )


def write_benchmark_json(report: ConflictRulesBenchmarkReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_benchmark_markdown(report: ConflictRulesBenchmarkReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    metrics = report.metrics
    lines = [
        "# 确定性冲突规则引擎评测报告",
        "",
        f"- 运行标识：`{report.run_id}`",
        f"- 生成时间：{report.generated_at.isoformat()}",
        f"- 数据集版本：`{report.dataset_version}`（全部为合成数据）",
        f"- 引擎版本：`{report.engine_version}`",
        f"- 用例数：{report.total_cases}（其中负例 {report.negative_cases} 个）",
        f"- 需求总数：{report.total_requirements}",
        f"- 通过用例：{report.passed_cases}/{report.total_cases}",
        "",
        "## 指标",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| relation_pair_precision | {metrics.relation_pair_precision:.4f} |",
        f"| relation_pair_recall | {metrics.relation_pair_recall:.4f} |",
        f"| relation_pair_f1 | {metrics.relation_pair_f1:.4f} |",
        f"| relation_type_accuracy | {metrics.relation_type_accuracy:.4f} |",
        f"| rule_id_accuracy | {metrics.rule_id_accuracy:.4f} |",
        (
            "| false_positive_rate_on_negative_cases | "
            f"{metrics.false_positive_rate_on_negative_cases:.4f} |"
        ),
        f"| dependency_edge_precision | {metrics.dependency_edge_precision:.4f} |",
        f"| dependency_edge_recall | {metrics.dependency_edge_recall:.4f} |",
        f"| dependency_edge_f1 | {metrics.dependency_edge_f1:.4f} |",
        f"| cycle_detection_accuracy | {metrics.cycle_detection_accuracy:.4f} |",
        f"| schema_valid_rate | {metrics.schema_valid_rate:.4f} |",
        f"| average_latency_ms | {metrics.average_latency_ms:.3f} |",
        "",
        "## 数据集覆盖的规则",
        "",
    ]
    lines.extend(f"- `{rule_id}`" for rule_id in report.covered_rule_ids)
    lines += [
        "",
        "## 用例结果",
        "",
        "| 用例 | 类别 | 负例 | 通过 | 预测关系数 | 期望关系数 | 环路(期望/实际) | 延迟(ms) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for result in report.case_results:
        lines.append(
            f"| {result.case_id} | {result.category} | "
            f"{'是' if result.is_negative else '否'} | "
            f"{'✅' if result.passed else '❌'} | "
            f"{result.predicted_relation_count} | {result.expected_relation_count} | "
            f"{'是' if result.cycle_expected else '否'}/"
            f"{'是' if result.cycle_detected else '否'} | "
            f"{result.latency_ms:.3f} |"
        )
    failures = [result for result in report.case_results if not result.passed]
    if failures:
        lines += ["", "## 未通过用例明细", ""]
        for result in failures:
            lines.append(f"### {result.case_id}")
            if result.missing_relations:
                lines.append(f"- 缺失关系：{result.missing_relations}")
            if result.unexpected_relations:
                lines.append(f"- 多余关系：{result.unexpected_relations}")
            if result.edge_mismatches:
                lines.append(f"- 依赖边差异：{result.edge_mismatches}")
            if not result.schema_valid:
                lines.append("- 输出未通过 Schema 校验")
            lines.append("")
    lines += [
        "",
        "> 说明：本报告由确定性规则引擎在合成数据上生成，不构成任何真实飞行批准、",
        "> 空域可用性或政策合规结论。",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the deterministic conflict-rules benchmark (offline)"
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    dataset = load_conflict_rules_dataset(args.dataset)
    report = run_conflict_rules_benchmark(dataset)
    write_benchmark_json(report, args.output_dir / "results.json")
    write_benchmark_markdown(report, args.output_dir / "report.md")
    print(
        f"conflict-rules benchmark {report.run_id}: "
        f"{report.passed_cases}/{report.total_cases} cases passed, "
        f"pair_f1={report.metrics.relation_pair_f1}, "
        f"edge_f1={report.metrics.dependency_edge_f1}"
    )
    return 0 if report.passed_cases == report.total_cases else 1


if __name__ == "__main__":
    raise SystemExit(main())
