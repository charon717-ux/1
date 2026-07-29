from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluation.department_scenarios import (
    DepartmentScenarioRunner,
    load_department_scenario_dataset,
    render_department_scenario_markdown,
)

DATASET_PATH = Path("data/eval/department_scenarios_v1.json")


def test_department_scenario_dataset_is_versioned_and_covers_ten_demand_owners() -> None:
    dataset = load_department_scenario_dataset(DATASET_PATH)

    assert dataset.version == "department-scenarios-v1"
    assert len(dataset.cases) == 10
    assert len({case.department for case in dataset.cases}) == 10
    assert {case.expected_scenario for case in dataset.cases} == {
        "urban_governance_inspection",
        "emergency_flood_control",
        "infrastructure_inspection",
    }
    assert all(case.data_classification == "synthetic" for case in dataset.cases)


@pytest.mark.asyncio
async def test_department_scenario_runner_records_stage_eight_cross_department_baseline() -> None:
    dataset = load_department_scenario_dataset(DATASET_PATH)

    report = await DepartmentScenarioRunner().run(dataset)

    assert report.total_cases == 10
    assert report.passed_cases + report.failed_cases == 10
    assert report.passed_cases == 10
    assert report.failed_cases == 0
    assert report.status == "diagnostic_baseline"
    assert any(result.template_fit == "partial" for result in report.case_results)
    assert all(result.user_question is None for result in report.case_results)
    metrics = {metric.key: metric for metric in report.metrics}
    assert set(metrics) == {
        "scenario_accuracy",
        "annotated_field_accuracy",
        "department_recognition_rate",
        "task_object_recognition_rate",
        "complete_case_pass_rate",
        "follow_up_required_rate",
    }
    assert all(metric.denominator > 0 for metric in metrics.values())
    assert metrics["department_recognition_rate"].value == 1.0
    assert metrics["task_object_recognition_rate"].value == 1.0
    markdown = render_department_scenario_markdown(dataset, report)
    assert "城市管理部门" in markdown
    assert "模板覆盖缺口" in markdown
    assert "合成用户提问" in markdown
