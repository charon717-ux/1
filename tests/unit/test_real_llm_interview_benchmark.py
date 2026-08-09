from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.interview_metrics import predicted_missing
from app.evaluation.real_llm_interview import RealLLMInterviewBenchmark
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.interview.templates import get_template_map
from app.llm.base import LLMResponse, ModelInvocationError
from app.schemas.evaluation import InterviewEvaluationCase
from app.schemas.interviews import ExtractedRequirementFields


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

    # Dataset version v1.2 adds 3 Jinan cases (interview 18 -> 21).
    assert report.total_cases == 21
    assert report.readiness_label == "同集评测阈值状态"
    assert report.evaluator_version.endswith(":tracked-test-model")
    assert any("tracked-prompt-v1" in item for item in report.limitations)
    assert metrics["invocation_success_rate"].value == 1.0
    assert metrics["prompt_tokens"].value == 2_100
    assert metrics["completion_tokens"].value == 420
    assert metrics["prompt_cache_hit_tokens"].value == 840
    assert metrics["prompt_cache_miss_tokens"].value == 1_260
    # These are deterministic outcomes of the *fake* extractor on the longer
    # Jinan texts (it under-extracts), not a statement about the real model.
    # v1.3 added the "济南市" prefix to the Jinan gold department_alias values
    # (kept verbatim per prompt rule), which the under-extracting fake model
    # cannot reproduce, so department_alias drops from 18/20 (0.9) to 17/20 (0.85).
    assert metrics["field_accuracy_department_alias"].value == pytest.approx(0.85)
    assert metrics["missing_information_precision"].value == pytest.approx(18 / 35)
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


def test_jinan_interview_cases_are_internally_consistent() -> None:
    """P1-4: the Jinan evaluation cases are well-formed and self-consistent.

    If a model extracts exactly the ``expected_fields`` for a case, the
    ``predicted_missing`` logic must reproduce the case's ``expected_missing``
    (no paid model involved -- a deterministic offline check).
    """
    dataset = load_evaluation_dataset(_dataset_path())
    jinan_cases = [
        case
        for case in dataset.cases
        if isinstance(case, InterviewEvaluationCase) and case.case_id.startswith("interview-jinan")
    ]
    assert len(jinan_cases) == 3
    assert {case.case_id for case in jinan_cases} == {
        "interview-jinan-urban-inspection",
        "interview-jinan-flood-control",
        "interview-jinan-bridge-inspection",
    }
    for case in jinan_cases:
        assert case.expected_scenario in {
            "urban_governance_inspection",
            "emergency_flood_control",
            "infrastructure_inspection",
        }
        # v1.4: business_problem is excluded from ``expected_fields`` (strict
        # string match) because the prompt defines it as a free-form short
        # summary. It is still a required template field and is always stated in
        # the Jinan texts, so a perfect extractor fills it and ``predicted_missing``
        # must NOT flag it. Build that "perfect extraction" here.
        perfect_fields = dict(case.expected_fields)
        perfect_fields["business_problem"] = "（自由简短摘要，文本中已给出）"
        output = ExtractedRequirementFields(
            scenario_type=case.expected_scenario,
            scenario_confidence=1.0,
            **perfect_fields,
        )
        assert predicted_missing(output) == set(case.expected_missing)
        # Every flagged missing field must genuinely be required by the template.
        required = get_template_map()[case.expected_scenario].required_fields
        assert set(case.expected_missing) <= set(required)
        # v1.4 contract: business_problem is required by the template but
        # deliberately absent from expected_fields — it must never be marked as
        # missing for these cases (the text always states a business problem).
        assert "business_problem" in required
        assert "business_problem" not in case.expected_fields
        assert "business_problem" not in case.expected_missing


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
