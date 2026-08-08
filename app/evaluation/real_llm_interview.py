from __future__ import annotations

import argparse
import asyncio
import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Protocol

from app.config import Settings
from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.interview_metrics import predicted_missing
from app.evaluation.reporting import write_json_report, write_markdown_report
from app.interview.llm_model import LLMInterviewExtractionModel
from app.llm.base import LLMResponse, ModelInvocationError
from app.provider_factory import build_interview_model
from app.schemas.evaluation import (
    EvaluationCaseResult,
    EvaluationDataset,
    EvaluationMetric,
    EvaluationReport,
    InterviewEvaluationCase,
)
from app.schemas.interviews import ExtractedRequirementFields

EVALUATOR_VERSION = "real-llm-interview-v2"


class TrackedInterviewModel(Protocol):
    prompt_version: str

    async def extract_with_response(
        self, text: str
    ) -> tuple[ExtractedRequirementFields, LLMResponse]: ...


class RealLLMInterviewBenchmark:
    def __init__(self, model: TrackedInterviewModel) -> None:
        self._model = model

    async def run(self, dataset: EvaluationDataset) -> EvaluationReport:
        cases = [case for case in dataset.cases if isinstance(case, InterviewEvaluationCase)]
        if not cases:
            raise ValueError("real LLM benchmark requires interview cases")

        started_at = datetime.now(UTC)
        results: list[EvaluationCaseResult] = []
        latencies: list[float] = []
        model_names: set[str] = set()
        scenario_correct = 0
        field_correct = 0
        field_total = sum(len(case.expected_fields) for case in cases)
        field_correct_by_name: dict[str, int] = defaultdict(int)
        field_total_by_name: dict[str, int] = defaultdict(int)
        for case in cases:
            for field_name in case.expected_fields:
                field_total_by_name[field_name] += 1
        missing_true_positive = 0
        missing_gold_total = sum(len(case.expected_missing) for case in cases)
        missing_predicted_total = 0
        missing_exact = 0
        schema_pass = 0
        prompt_tokens = 0
        prompt_token_observations = 0
        completion_tokens = 0
        completion_token_observations = 0
        cache_hit_tokens = 0
        cache_hit_observations = 0
        cache_miss_tokens = 0
        cache_miss_observations = 0
        reasoning_tokens = 0
        reasoning_token_observations = 0
        total_tokens = 0
        total_token_observations = 0

        for case in cases:
            case_started = perf_counter()
            checks = {
                "execution": False,
                "scenario": False,
                "fields": False,
                "missing_information": False,
                "schema": False,
            }
            error_code: str | None = None
            try:
                output, invocation = await self._model.extract_with_response(case.text)
                checks["execution"] = True
                checks["schema"] = True
                schema_pass += 1
                checks["scenario"] = output.scenario_type == case.expected_scenario
                scenario_correct += checks["scenario"]

                field_matches = {
                    field_name: getattr(output, field_name) == expected
                    for field_name, expected in case.expected_fields.items()
                }
                for field_name, matched in field_matches.items():
                    field_correct_by_name[field_name] += matched
                    checks[f"field:{field_name}"] = matched
                field_correct += sum(field_matches.values())
                checks["fields"] = all(field_matches.values())

                actual_missing = predicted_missing(output)
                expected_missing = set(case.expected_missing)
                missing_predicted_total += len(actual_missing)
                missing_true_positive += len(actual_missing & expected_missing)
                checks["missing_information"] = actual_missing == expected_missing
                missing_exact += checks["missing_information"]
                for field_name in actual_missing | expected_missing:
                    checks[f"missing:{field_name}"] = (field_name in actual_missing) == (
                        field_name in expected_missing
                    )

                model_names.add(invocation.model_name)
                if invocation.prompt_tokens is not None:
                    prompt_tokens += invocation.prompt_tokens
                    prompt_token_observations += 1
                if invocation.completion_tokens is not None:
                    completion_tokens += invocation.completion_tokens
                    completion_token_observations += 1
                if invocation.prompt_cache_hit_tokens is not None:
                    cache_hit_tokens += invocation.prompt_cache_hit_tokens
                    cache_hit_observations += 1
                if invocation.prompt_cache_miss_tokens is not None:
                    cache_miss_tokens += invocation.prompt_cache_miss_tokens
                    cache_miss_observations += 1
                if invocation.reasoning_tokens is not None:
                    reasoning_tokens += invocation.reasoning_tokens
                    reasoning_token_observations += 1
                if (
                    invocation.prompt_tokens is not None
                    and invocation.completion_tokens is not None
                ):
                    total_tokens += invocation.prompt_tokens + invocation.completion_tokens
                    total_token_observations += 1
            except ModelInvocationError as exc:
                error_code = exc.code

            latency_ms = (perf_counter() - case_started) * 1_000
            latencies.append(latency_ms)
            results.append(
                EvaluationCaseResult(
                    case_id=case.case_id,
                    kind="interview",
                    passed=all(checks.values()),
                    latency_ms=latency_ms,
                    checks=checks,
                    error_code=error_code,
                )
            )

        successful = schema_pass
        total = len(cases)
        metrics = [
            _ratio_metric(
                "invocation_success_rate", "真实模型调用成功率", successful, total, minimum=1.0
            ),
            _ratio_metric(
                "scenario_classification_accuracy",
                "场景分类准确率",
                scenario_correct,
                total,
                minimum=0.85,
            ),
            _ratio_metric(
                "key_field_extraction_accuracy",
                "关键字段抽取准确率",
                field_correct,
                field_total,
                minimum=0.80,
            ),
            _ratio_metric(
                "missing_information_recall",
                "必填缺失信息召回率",
                missing_true_positive,
                missing_gold_total,
                minimum=0.90,
            ),
            _ratio_metric(
                "missing_information_exact_match",
                "缺失字段集合完全匹配率",
                missing_exact,
                total,
                minimum=0.80,
            ),
            _informational_ratio_metric(
                "missing_information_precision",
                "缺失信息精确率",
                missing_true_positive,
                missing_predicted_total,
            ),
            _informational_ratio_metric(
                "missing_information_false_positive_rate",
                "缺失信息误报率",
                missing_predicted_total - missing_true_positive,
                missing_predicted_total,
            ),
            _ratio_metric(
                "schema_pass_rate", "Pydantic Schema 通过率", schema_pass, total, minimum=1.0
            ),
            _token_metric(
                "prompt_tokens",
                "输入 Token 总数",
                prompt_tokens,
                prompt_token_observations,
                total,
            ),
            _token_metric(
                "prompt_cache_hit_tokens",
                "缓存命中输入 Token",
                cache_hit_tokens,
                cache_hit_observations,
                total,
            ),
            _token_metric(
                "prompt_cache_miss_tokens",
                "缓存未命中输入 Token",
                cache_miss_tokens,
                cache_miss_observations,
                total,
            ),
            _token_metric(
                "completion_tokens",
                "输出 Token 总数",
                completion_tokens,
                completion_token_observations,
                total,
            ),
            _token_metric(
                "reasoning_tokens",
                "推理 Token 总数",
                reasoning_tokens,
                reasoning_token_observations,
                total,
            ),
            _average_token_metric(total_tokens, total_token_observations),
            _latency_metric("average_latency_ms", "平均延迟", sum(latencies) / total),
            _latency_metric("p95_latency_ms", "P95 延迟", _percentile(latencies, 0.95)),
        ]
        metrics.extend(
            _informational_ratio_metric(
                f"field_accuracy_{field_name}",
                f"字段准确率：{field_name}",
                field_correct_by_name[field_name],
                count,
            )
            for field_name, count in sorted(field_total_by_name.items())
        )
        gated = [metric for metric in metrics if metric.status in {"pass", "fail"}]
        model_label = ",".join(sorted(model_names)) or "no-successful-response"
        return EvaluationReport(
            dataset_version=f"{dataset.version}/interview-subset",
            evaluator_version=f"{EVALUATOR_VERSION}:{model_label}",
            started_at=started_at,
            completed_at=datetime.now(UTC),
            total_cases=total,
            passed_cases=sum(result.passed for result in results),
            failed_cases=sum(not result.passed for result in results),
            readiness="ready"
            if all(metric.status == "pass" for metric in gated)
            else "needs_review",
            readiness_label="同集评测阈值状态",
            metrics=metrics,
            case_results=results,
            limitations=[
                f"实际响应模型：{model_label}；密钥、原始提示词和模型原文未写入报告。",
                f"需求抽取 Prompt 版本：{self._model.prompt_version}。",
                "仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。",
                "字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。",
                "延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。",
                "Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。",
                f"Prompt 在同一 {total} 条数据上迭代调优，本结果属于 in-sample 诊断，"
                "未经独立 holdout 验证。",
            ],
        )


def _ratio_metric(
    key: str,
    label: str,
    numerator: int,
    denominator: int,
    *,
    minimum: float,
) -> EvaluationMetric:
    value = numerator / denominator if denominator else None
    return EvaluationMetric(
        key=key,
        label=label,
        value=value,
        numerator=numerator,
        denominator=denominator,
        unit="ratio",
        status="unavailable" if value is None else ("pass" if value >= minimum else "fail"),
        threshold=minimum,
    )


def _token_metric(
    key: str,
    label: str,
    value: int,
    observations: int,
    expected_observations: int,
) -> EvaluationMetric:
    return EvaluationMetric(
        key=key,
        label=label,
        value=float(value) if observations else None,
        numerator=value,
        denominator=observations,
        unit="tokens",
        status="informational" if observations else "unavailable",
        notes=(
            None
            if observations == expected_observations
            else f"上游仅为 {observations}/{expected_observations} 个成功案例返回该字段"
        ),
    )


def _average_token_metric(total_tokens: int, observations: int) -> EvaluationMetric:
    return EvaluationMetric(
        key="average_tokens_per_case",
        label="平均 Token 消耗",
        value=total_tokens / observations if observations else None,
        numerator=total_tokens,
        denominator=observations,
        unit="tokens",
        status="informational" if observations else "unavailable",
        notes="仅统计同时返回输入与输出 Token 的案例；不包含价格推算",
    )


def _informational_ratio_metric(
    key: str,
    label: str,
    numerator: int,
    denominator: int,
) -> EvaluationMetric:
    return EvaluationMetric(
        key=key,
        label=label,
        value=numerator / denominator if denominator else None,
        numerator=numerator,
        denominator=denominator,
        unit="ratio",
        status="informational" if denominator else "unavailable",
    )


def _latency_metric(key: str, label: str, value: float) -> EvaluationMetric:
    return EvaluationMetric(
        key=key,
        label=label,
        value=value,
        unit="milliseconds",
        status="informational",
        notes="串行墙钟时间，不是生产 SLA",
    )


def _percentile(values: Sequence[float], quantile: float) -> float:
    ordered = sorted(values)
    index = max(math.ceil(len(ordered) * quantile) - 1, 0)
    return ordered[index]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the real LLM interview benchmark")
    parser.add_argument(
        "--dataset", type=Path, default=Path("data/eval/golden_requirements_v1.json")
    )
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    return parser


async def _run(args: argparse.Namespace) -> int:
    settings = Settings()
    if settings.llm_provider != "openai_compatible":
        raise ValueError("real LLM benchmark requires LARA_LLM_PROVIDER=openai_compatible")
    model = build_interview_model(settings)
    if not isinstance(model, LLMInterviewExtractionModel):
        raise ValueError("real LLM benchmark requires the tracked LLM interview model")
    report = await RealLLMInterviewBenchmark(model).run(load_evaluation_dataset(args.dataset))
    write_json_report(report, args.json_output)
    write_markdown_report(report, args.markdown_output)
    print(
        f"real LLM evaluation {report.run_id}: {report.passed_cases}/{report.total_cases} "
        f"cases, readiness={report.readiness}"
    )
    return 0 if report.readiness == "ready" else 1


def main() -> int:
    try:
        return asyncio.run(_run(_parser().parse_args()))
    except (ModelInvocationError, OSError, ValueError) as exc:
        print(f"real_llm_benchmark_error={exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
