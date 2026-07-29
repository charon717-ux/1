from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.conflict_rules import default_rules
from app.evaluation.conflict_rules_benchmark import (
    ConflictRuleDataset,
    load_conflict_rules_dataset,
    run_conflict_rules_benchmark,
    write_benchmark_json,
    write_benchmark_markdown,
)

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "eval" / "conflict_rules_v1.json"


@pytest.fixture(scope="module")
def dataset() -> ConflictRuleDataset:
    return load_conflict_rules_dataset(DATASET_PATH)


def test_dataset_meets_size_and_safety_requirements(dataset: ConflictRuleDataset) -> None:
    assert len(dataset.cases) >= 20
    total_requirements = sum(len(case.requirements) for case in dataset.cases)
    assert 50 <= total_requirements <= 70
    assert dataset.data_classification == "synthetic"
    negative_cases = [case for case in dataset.cases if case.is_negative]
    assert len(negative_cases) >= 3
    for case in negative_cases:
        assert case.expected_relations == []


def test_dataset_covers_every_enabled_pairwise_rule(dataset: ConflictRuleDataset) -> None:
    enabled_rule_ids = {rule.rule_id for rule in default_rules()}
    expected_rule_ids = {
        expected.rule_id for case in dataset.cases for expected in case.expected_relations
    }
    assert enabled_rule_ids <= expected_rule_ids, (
        f"未被评测集覆盖的启用规则：{sorted(enabled_rule_ids - expected_rule_ids)}"
    )


def test_benchmark_reaches_deterministic_targets(dataset: ConflictRuleDataset) -> None:
    report = run_conflict_rules_benchmark(dataset)

    assert report.passed_cases == report.total_cases
    metrics = report.metrics
    assert metrics.relation_pair_precision == 1.0
    assert metrics.relation_pair_recall == 1.0
    assert metrics.relation_pair_f1 == 1.0
    assert metrics.relation_type_accuracy == 1.0
    assert metrics.rule_id_accuracy == 1.0
    assert metrics.false_positive_rate_on_negative_cases == 0.0
    assert metrics.dependency_edge_f1 == 1.0
    assert metrics.cycle_detection_accuracy == 1.0
    assert metrics.schema_valid_rate == 1.0
    assert metrics.average_latency_ms >= 0.0


def test_benchmark_is_deterministic_across_runs(dataset: ConflictRuleDataset) -> None:
    first = run_conflict_rules_benchmark(dataset)
    second = run_conflict_rules_benchmark(dataset)

    assert first.run_id == second.run_id
    first_payload = first.model_dump(mode="json", exclude={"generated_at", "case_results"})
    second_payload = second.model_dump(mode="json", exclude={"generated_at", "case_results"})
    # Latency varies between runs; everything else must be identical.
    first_payload["metrics"].pop("average_latency_ms")
    second_payload["metrics"].pop("average_latency_ms")
    assert first_payload == second_payload


def test_benchmark_writers_produce_files(dataset: ConflictRuleDataset, tmp_path: Path) -> None:
    report = run_conflict_rules_benchmark(dataset)
    json_path = tmp_path / "results.json"
    markdown_path = tmp_path / "report.md"

    write_benchmark_json(report, json_path)
    write_benchmark_markdown(report, markdown_path)

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["dataset_version"] == dataset.version
    assert payload["metrics"]["relation_pair_f1"] == 1.0
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "relation_pair_f1" in markdown
    assert "不构成任何真实飞行批准" in markdown
