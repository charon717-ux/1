from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.real_llm_interview import RealLLMInterviewBenchmark
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.llm.base import LLMResponse, ModelInvocationError


class TrackedDeterministicModel:
    prompt_version = "tracked-prompt-v1"

    def __init__(self) -> None:
        self._model = DeterministicFakeInterviewModel()

    async def extract_with_response(self, text: str):  # type: ignore[no-untyped-def]
        output = await self._model.extract(text)
        return output, LLMResponse(
            content="redacted-after-validation",
            model_name="tracked-test-model",
            prompt_tokens=100,
            completion_tokens=20,
            prompt_cache_hit_tokens=40,
            prompt_cache_miss_tokens=60,
        )


def _dataset_path() -> Path:
    return Path("data/eval/golden_requirements_v1.json")


@pytest.mark.asyncio
async def test_real_llm_benchmark_scores_only_interview_cases_and_tracks_usage() -> None:
    dataset = load_evaluation_dataset(_dataset_path())

    report = await RealLLMInterviewBenchmark(TrackedDeterministicModel()).run(dataset)
    metrics = {metric.key: metric for metric in report.metrics}

    assert report.total_cases == 18
    assert report.readiness_label == "同集评测阈值状态"
    assert report.evaluator_version.endswith(":tracked-test-model")
    assert any("tracked-prompt-v1" in item for item in report.limitations)
    assert metrics["invocation_success_rate"].value == 1.0
    assert metrics["prompt_tokens"].value == 1_800
    assert metrics["completion_tokens"].value == 360
    assert metrics["prompt_cache_hit_tokens"].value == 720
    assert metrics["prompt_cache_miss_tokens"].value == 1_080
    assert metrics["field_accuracy_department_alias"].value == 1.0
    assert metrics["missing_information_precision"].value == pytest.approx(15 / 18)
    assert all(result.input_excerpt is None for result in report.case_results)
    assert any("field:department_alias" in result.checks for result in report.case_results)
    assert "A区主干河道" not in report.model_dump_json()


@pytest.mark.asyncio
async def test_real_llm_benchmark_records_provider_failures_without_fabricating_scores() -> None:
    class FailingModel:
        prompt_version = "failing-prompt-v1"

        async def extract_with_response(self, text: str):  # type: ignore[no-untyped-def]
            del text
            raise ModelInvocationError("synthetic provider failure")

    report = await RealLLMInterviewBenchmark(FailingModel()).run(
        load_evaluation_dataset(_dataset_path())
    )
    metrics = {metric.key: metric for metric in report.metrics}

    assert report.passed_cases == 0
    assert report.readiness == "needs_review"
    assert metrics["invocation_success_rate"].value == 0.0
    assert metrics["prompt_tokens"].value is None
    assert metrics["prompt_tokens"].status == "unavailable"
    assert {result.error_code for result in report.case_results} == {"MODEL_INVOCATION_FAILED"}


@pytest.mark.asyncio
async def test_real_llm_benchmark_marks_missing_usage_as_unavailable() -> None:
    class NoUsageModel:
        prompt_version = "no-usage-prompt-v1"

        def __init__(self) -> None:
            self._model = DeterministicFakeInterviewModel()

        async def extract_with_response(self, text: str):  # type: ignore[no-untyped-def]
            output = await self._model.extract(text)
            return output, LLMResponse(
                content="redacted-after-validation",
                model_name="no-usage-test-model",
            )

    report = await RealLLMInterviewBenchmark(NoUsageModel()).run(
        load_evaluation_dataset(_dataset_path())
    )
    metrics = {metric.key: metric for metric in report.metrics}

    for key in (
        "prompt_tokens",
        "completion_tokens",
        "prompt_cache_hit_tokens",
        "prompt_cache_miss_tokens",
        "reasoning_tokens",
        "average_tokens_per_case",
    ):
        assert metrics[key].value is None
        assert metrics[key].status == "unavailable"
