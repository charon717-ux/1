from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.interview.fake_model import DeterministicFakeInterviewModel
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.schemas.domain import DataClassification, StrictModel, TraceableValue
from app.services.interviews import InterviewService

ExpectedValue = str | list[str]
ActualValue = str | list[str] | None


class DepartmentScenarioRequirements(StrictModel):
    objective: str = Field(min_length=1, max_length=500)
    required_capabilities: list[str] = Field(min_length=1, max_length=20)
    required_data: list[str] = Field(min_length=1, max_length=20)
    expected_outputs: list[str] = Field(min_length=1, max_length=20)
    constraints: list[str] = Field(min_length=1, max_length=20)


class DepartmentScenarioCase(StrictModel):
    case_id: str = Field(min_length=1, max_length=128)
    department: str = Field(min_length=1, max_length=128)
    data_classification: Literal["synthetic"]
    template_fit: Literal["direct", "partial"]
    template_gap: str | None = Field(default=None, max_length=500)
    user_question: str = Field(min_length=1, max_length=4_000)
    expected_scenario: Literal[
        "urban_governance_inspection",
        "emergency_flood_control",
        "infrastructure_inspection",
    ]
    expected_fields: dict[str, ExpectedValue] = Field(min_length=1, max_length=20)
    scenario_requirements: DepartmentScenarioRequirements


class DepartmentScenarioDataset(StrictModel):
    version: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    cases: list[DepartmentScenarioCase] = Field(min_length=1, max_length=30)


class DepartmentScenarioMetric(StrictModel):
    key: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    numerator: int = Field(ge=0)
    denominator: int = Field(gt=0)
    value: float = Field(ge=0.0, le=1.0)


class DepartmentScenarioCaseResult(StrictModel):
    case_id: str
    department: str
    expected_scenario: str
    actual_scenario: str | None
    template_fit: Literal["direct", "partial"]
    template_gap: str | None
    passed: bool
    checks: dict[str, bool]
    actual_fields: dict[str, ActualValue]
    missing_information: list[str]
    clarification_questions: list[str]
    user_question: None = None


class DepartmentScenarioReport(StrictModel):
    dataset_version: str
    evaluator_version: str = "department-scenario-evaluator-v1"
    generated_at: datetime
    total_cases: int = Field(ge=0)
    passed_cases: int = Field(ge=0)
    failed_cases: int = Field(ge=0)
    status: Literal["diagnostic_baseline"] = "diagnostic_baseline"
    metrics: list[DepartmentScenarioMetric]
    case_results: list[DepartmentScenarioCaseResult]
    limitations: list[str]


def load_department_scenario_dataset(path: Path) -> DepartmentScenarioDataset:
    return DepartmentScenarioDataset.model_validate_json(path.read_text(encoding="utf-8"))


class DepartmentScenarioRunner:
    async def run(self, dataset: DepartmentScenarioDataset) -> DepartmentScenarioReport:
        results: list[DepartmentScenarioCaseResult] = []
        field_correct = 0
        field_total = 0
        scenario_correct = 0
        department_correct = 0
        task_object_correct = 0
        follow_up_required = 0

        for case in dataset.cases:
            service = InterviewService(
                repository=InMemoryInterviewRepository(),
                document_repository=InMemoryDocumentRepository(),
                extraction_model=DeterministicFakeInterviewModel(),
                max_questions_per_round=3,
            )
            session = await service.start(
                initial_message=case.user_question,
                document_id=None,
                data_classification=DataClassification.SYNTHETIC,
                max_question_rounds=5,
            )
            draft = session.draft
            actual_scenario = _scalar_value(draft.scenario_type)
            checks = {
                "scenario_type": actual_scenario == case.expected_scenario,
                "business_problem_present": _scalar_value(draft.business_problem) is not None,
            }
            actual_fields: dict[str, ActualValue] = {}
            for field_name, expected in case.expected_fields.items():
                actual = _draft_field_value(draft, field_name)
                actual_fields[field_name] = actual
                checks[field_name] = _matches(actual, expected)

            field_correct += sum(checks.values())
            field_total += len(checks)
            scenario_correct += checks["scenario_type"]
            department_correct += checks.get("department_alias", False)
            task_object_correct += checks.get("task_objects", False)
            follow_up_required += bool(draft.missing_information)
            results.append(
                DepartmentScenarioCaseResult(
                    case_id=case.case_id,
                    department=case.department,
                    expected_scenario=case.expected_scenario,
                    actual_scenario=actual_scenario,
                    template_fit=case.template_fit,
                    template_gap=case.template_gap,
                    passed=all(checks.values()),
                    checks=checks,
                    actual_fields=actual_fields,
                    missing_information=draft.missing_information,
                    clarification_questions=draft.clarification_questions,
                )
            )

        total = len(results)
        passed = sum(result.passed for result in results)
        return DepartmentScenarioReport(
            dataset_version=dataset.version,
            generated_at=datetime.now(UTC),
            total_cases=total,
            passed_cases=passed,
            failed_cases=total - passed,
            metrics=[
                _metric("scenario_accuracy", "场景分类准确率", scenario_correct, total),
                _metric(
                    "annotated_field_accuracy",
                    "标注字段准确率",
                    field_correct,
                    field_total,
                ),
                _metric(
                    "department_recognition_rate",
                    "部门识别率",
                    department_correct,
                    total,
                ),
                _metric(
                    "task_object_recognition_rate",
                    "作业对象识别率",
                    task_object_correct,
                    total,
                ),
                _metric("complete_case_pass_rate", "完整案例通过率", passed, total),
                _metric(
                    "follow_up_required_rate",
                    "需要继续追问比例",
                    follow_up_required,
                    total,
                ),
            ],
            case_results=results,
            limitations=[
                "全部提问和部门要求均为合成演示数据，不代表任何真实部门正式需求。",
                "本报告诊断确定性 Fake 访谈抽取器和现有三类模板，不代表真实大模型效果。",
                "模板部分适配的案例用于暴露词表和领域 Schema 缺口，不作为发布失败门禁。",
                "系统输出仅供需求分析演示，不构成飞行审批、安全保证或正式决策。",
            ],
        )


def render_department_scenario_markdown(
    dataset: DepartmentScenarioDataset,
    report: DepartmentScenarioReport,
) -> str:
    result_map = {result.case_id: result for result in report.case_results}
    lines = [
        "# 跨部门低空场景模拟评测报告",
        "",
        f"- 数据集：`{report.dataset_version}`",
        f"- 评测器：`{report.evaluator_version}`",
        f"- 生成时间：`{report.generated_at.isoformat()}`",
        (
            f"- 案例：{report.total_cases}（完整通过 {report.passed_cases}，"
            f"发现缺口 {report.failed_cases}）"
        ),
        f"- 状态：`{report.status}`（诊断基线，不是发布门禁）",
        "",
        "## 汇总指标",
        "",
        "| 指标 | 分子/分母 | 实测值 |",
        "|---|---:|---:|",
    ]
    for metric in report.metrics:
        lines.append(
            f"| {metric.label} | {metric.numerator}/{metric.denominator} | "
            f"{metric.value * 100:.2f}% |"
        )

    lines.extend(
        [
            "",
            "## 逐部门结果",
            "",
            "| 部门/主体 | 模板适配 | 场景分类 | 完整通过 | 待追问字段 |",
            "|---|---|---|---|---|",
        ]
    )
    for case in dataset.cases:
        result = result_map[case.case_id]
        missing = "、".join(result.missing_information) or "无"
        lines.append(
            f"| {case.department} | {case.template_fit} | "
            f"{result.actual_scenario or '未识别'} | "
            f"{'是' if result.passed else '否'} | {missing} |"
        )

    lines.extend(["", "## 合成用户提问与场景要求", ""])
    for index, case in enumerate(dataset.cases, start=1):
        result = result_map[case.case_id]
        requirements = case.scenario_requirements
        failed_checks = [name for name, passed in result.checks.items() if not passed]
        lines.extend(
            [
                f"### {index}. {case.department}",
                "",
                f"- 合成用户提问：{case.user_question}",
                f"- 目标场景：`{case.expected_scenario}`",
                f"- 业务目标：{requirements.objective}",
                f"- 所需能力：{'、'.join(requirements.required_capabilities)}",
                f"- 所需数据：{'、'.join(requirements.required_data)}",
                f"- 期望输出：{'、'.join(requirements.expected_outputs)}",
                f"- 约束：{'、'.join(requirements.constraints)}",
                f"- 实测：{'通过' if result.passed else '未完整通过'}",
                f"- 未通过检查：{'、'.join(failed_checks) or '无'}",
                f"- 当前追问：{'；'.join(result.clarification_questions) or '无'}",
                f"- 模板覆盖缺口：{case.template_gap or '无，当前模板直接适配'}",
                "",
            ]
        )

    lines.extend(["## 限制", ""])
    lines.extend(f"- {item}" for item in report.limitations)
    lines.append("")
    return "\n".join(lines)


def write_department_scenario_reports(
    dataset: DepartmentScenarioDataset,
    report: DepartmentScenarioReport,
    *,
    json_path: Path,
    markdown_path: Path,
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(
        render_department_scenario_markdown(dataset, report),
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the department scenario diagnostic eval")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    return parser


async def _run(args: argparse.Namespace) -> int:
    dataset = load_department_scenario_dataset(args.dataset)
    report = await DepartmentScenarioRunner().run(dataset)
    write_department_scenario_reports(
        dataset,
        report,
        json_path=args.json_output,
        markdown_path=args.markdown_output,
    )
    print(
        f"department scenario evaluation: {report.passed_cases}/{report.total_cases} "
        f"complete cases, status={report.status}"
    )
    return 0


def main() -> int:
    return asyncio.run(_run(build_parser().parse_args()))


def _metric(key: str, label: str, numerator: int, denominator: int) -> DepartmentScenarioMetric:
    return DepartmentScenarioMetric(
        key=key,
        label=label,
        numerator=numerator,
        denominator=denominator,
        value=numerator / denominator,
    )


def _scalar_value(value: TraceableValue[str] | None) -> str | None:
    if value is None or value.value == "unknown":
        return None
    return value.value


def _draft_field_value(draft: object, field_name: str) -> ActualValue:
    value = getattr(draft, field_name)
    if isinstance(value, TraceableValue):
        return _scalar_value(value)
    if isinstance(value, list):
        return [item.value if isinstance(item, TraceableValue) else str(item) for item in value]
    return None


def _matches(actual: ActualValue, expected: ExpectedValue) -> bool:
    if isinstance(expected, list):
        return isinstance(actual, list) and set(actual) == set(expected)
    return actual == expected


if __name__ == "__main__":
    raise SystemExit(main())
