from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.reporting import render_markdown_report
from app.evaluation.runner import EvaluationRunner
from app.schemas.evaluation import EvaluationReport

DATASET_PATH = Path("data/eval/golden_requirements_v1.json")


def test_golden_dataset_is_versioned_bounded_and_covers_required_case_families() -> None:
    dataset = load_evaluation_dataset(DATASET_PATH)

    assert dataset.version == "golden-requirements-v1.4"
    assert 30 <= len(dataset.cases) <= 50
    assert len({case.case_id for case in dataset.cases}) == len(dataset.cases)
    assert {case.kind for case in dataset.cases} == {
        "interview",
        "retrieval",
        "schema",
        "security",
        "upload",
        "workflow",
    }
    policy_cases = [
        case for case in dataset.cases if case.kind == "retrieval" and "public-policy" in case.tags
    ]
    assert len(policy_cases) == 4
    assert all(case.relevance_grades and case.relevant_chunks for case in policy_cases)
    assert all(
        document.data_classification.value == "public"
        for case in policy_cases
        for document in case.documents
    )


@pytest.mark.asyncio
async def test_full_evaluation_uses_code_graders_and_emits_honest_metrics() -> None:
    dataset = load_evaluation_dataset(DATASET_PATH)

    report = await EvaluationRunner().run(dataset)

    assert report.total_cases == len(dataset.cases)
    assert report.passed_cases + report.failed_cases == report.total_cases
    assert len(report.case_results) == report.total_cases
    metrics = {metric.key: metric for metric in report.metrics}
    assert set(metrics) == {
        "scenario_classification_accuracy",
        "key_field_extraction_accuracy",
        "missing_information_recall",
        "schema_pass_rate",
        "citation_correctness",
        "cross_region_misuse_rate",
        "document_recall_at_5",
        "document_precision_at_5",
        "retrieval_hit_at_1",
        "retrieval_hit_at_5",
        "retrieval_mrr_at_10",
        "retrieval_ndcg_at_10",
        "chunk_recall_at_5",
        "unsupported_claim_rate",
        "capability_match_coverage",
        "workflow_expected_state_rate",
        "average_latency_ms",
        "average_tokens_per_observed_case",
        "error_rate",
    }
    assert metrics["average_latency_ms"].value is not None
    assert metrics["average_tokens_per_observed_case"].status == "unavailable"
    assert metrics["average_tokens_per_observed_case"].value is None
    for key in {
        "document_recall_at_5",
        "document_precision_at_5",
        "retrieval_hit_at_1",
        "retrieval_hit_at_5",
        "retrieval_mrr_at_10",
        "retrieval_ndcg_at_10",
        "chunk_recall_at_5",
    }:
        assert metrics[key].status in {"pass", "fail"}
        assert metrics[key].denominator == 10
    assert all(result.input_excerpt is None for result in report.case_results)

    restored = EvaluationReport.model_validate_json(report.model_dump_json())
    assert restored == report
    markdown = render_markdown_report(report)
    assert "- 发布门禁：`ready`" in markdown
    assert "threshold=0.8；逐查询宏平均；相关性等级大于 0 视为相关" in markdown
