"""Strategy execution, provider gating and runner CLI tests (all offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import app.evaluation.semantic_conflicts.runner as runner_mod
from app.evaluation.semantic_conflicts.dataset import load_dataset
from app.evaluation.semantic_conflicts.normalize import (
    build_case_inputs,
    stable_requirement_uuid,
)
from app.evaluation.semantic_conflicts.runner import (
    EXIT_CASE_FAILURES,
    EXIT_CONFIG_ERROR,
    EXIT_OK,
    ConfigurationError,
    build_parser,
    check_provider_gate,
    main,
    select_cases,
)
from app.evaluation.semantic_conflicts.schemas import (
    SemanticEvaluationCase,
    StrategyResult,
)
from app.evaluation.semantic_conflicts.strategies import (
    build_strategy_context,
    make_fake_llm_client,
    run_strategy,
)

DEV_PATH = Path("data/eval/semantic_conflicts_dev_v1.json")


@pytest.fixture(scope="module")
def dev_dataset():
    return load_dataset(DEV_PATH)


@pytest.fixture(scope="module")
def sample_case(dev_dataset) -> SemanticEvaluationCase:
    return sorted(dev_dataset.cases, key=lambda c: c.case_id)[0]


def _ctx(case: SemanticEvaluationCase):
    normalized, id_map = build_case_inputs(case)
    return build_strategy_context(
        case,
        normalized=normalized,
        id_map=id_map,
        llm_client=make_fake_llm_client(),
        provider="fake",
        model="fake-deterministic-v1",
        simulated=True,
    )


# --------------------------------------------------------------------------- #
# normalization helpers
# --------------------------------------------------------------------------- #
class TestNormalization:
    def test_stable_uuid_is_deterministic(self) -> None:
        a = stable_requirement_uuid(case_id="dev-001", req_id="R1")
        b = stable_requirement_uuid(case_id="dev-001", req_id="R1")
        c = stable_requirement_uuid(case_id="dev-001", req_id="R2")
        assert a == b
        assert a != c

    def test_build_case_inputs_mapping(self, sample_case) -> None:
        normalized, id_map = build_case_inputs(sample_case)
        assert len(normalized) == len(sample_case.requirements)
        assert set(id_map) == {r.id for r in sample_case.requirements}
        for nr in normalized:
            assert nr.requirement_id in id_map.values()


# --------------------------------------------------------------------------- #
# strategies (fake, offline)
# --------------------------------------------------------------------------- #
class TestStrategies:
    async def test_deterministic_only_runs_offline(self, sample_case) -> None:
        result = await run_strategy("deterministic_only", sample_case, _ctx(sample_case))
        assert result.strategy == "deterministic_only"
        assert result.llm_calls_used == 0
        assert result.simulated is True
        assert result.usage.available is False

    async def test_deterministic_only_detects_deterministic_case(self, dev_dataset) -> None:
        det_cases = [c for c in dev_dataset.cases if "deterministic_detectable" in c.tags]
        assert det_cases, "dev set must contain deterministic_detectable cases"
        case = det_cases[0]
        result = await run_strategy("deterministic_only", case, _ctx(case))
        assert result.predicted_relations, "deterministic engine should find the conflict"

    async def test_llm_direct_fake_abstains_every_pair(self, sample_case) -> None:
        result = await run_strategy("llm_direct", sample_case, _ctx(sample_case))
        n = len(sample_case.requirements)
        expected_pairs = n * (n - 1) // 2
        assert result.strategy == "llm_direct"
        assert len(result.candidate_pairs) == expected_pairs
        assert len(result.abstained_pairs) == expected_pairs
        assert result.predicted_relations == []
        assert result.llm_calls_used >= expected_pairs

    async def test_llm_direct_uses_friendly_ids(self, sample_case) -> None:
        result = await run_strategy("llm_direct", sample_case, _ctx(sample_case))
        friendly_ids = {r.id for r in sample_case.requirements}
        for left, right in result.abstained_pairs:
            assert left in friendly_ids
            assert right in friendly_ids

    async def test_hybrid_full_runs_and_reports_status(self, sample_case) -> None:
        result = await run_strategy("hybrid_full", sample_case, _ctx(sample_case))
        assert result.strategy == "hybrid_full"
        assert result.final_status is not None
        assert result.simulated is True
        assert any(note.startswith("workflow_steps_used=") for note in result.notes)

    async def test_hybrid_without_evidence_review_runs(self, sample_case) -> None:
        result = await run_strategy(
            "hybrid_without_evidence_review", sample_case, _ctx(sample_case)
        )
        assert result.strategy == "hybrid_without_evidence_review"
        assert result.final_status is not None

    async def test_unknown_strategy_rejected(self, sample_case) -> None:
        with pytest.raises(ValueError, match="unknown strategy"):
            await run_strategy("no_such_strategy", sample_case, _ctx(sample_case))

    async def test_hybrid_result_ids_are_friendly(self, dev_dataset) -> None:
        det_cases = [c for c in dev_dataset.cases if "deterministic_detectable" in c.tags]
        case = det_cases[0]
        result = await run_strategy("hybrid_full", case, _ctx(case))
        friendly_ids = {r.id for r in case.requirements}
        for pred in result.predicted_relations:
            assert pred.left_requirement_id in friendly_ids
            assert pred.right_requirement_id in friendly_ids


# --------------------------------------------------------------------------- #
# provider gate
# --------------------------------------------------------------------------- #
class TestProviderGate:
    def test_fake_provider_always_allowed(self) -> None:
        check_provider_gate("fake", {})  # must not raise

    def test_real_provider_without_flag_rejected(self) -> None:
        with pytest.raises(ConfigurationError, match="ALLOW_PAID_EVALUATION"):
            check_provider_gate("openai_compatible", {})

    def test_real_provider_with_flag_but_no_keys_rejected(self) -> None:
        with pytest.raises(ConfigurationError, match="NOT_CONFIGURED"):
            check_provider_gate("openai_compatible", {"ALLOW_PAID_EVALUATION": "1"})

    def test_real_provider_fully_configured_allowed(self) -> None:
        check_provider_gate(
            "openai_compatible",
            {
                "ALLOW_PAID_EVALUATION": "1",
                "LLM_API_BASE": "https://example.com/v1",
                "LLM_API_KEY": "k",
            },
        )


# --------------------------------------------------------------------------- #
# case selection
# --------------------------------------------------------------------------- #
class TestCaseSelection:
    def test_stable_sort_order(self, dev_dataset) -> None:
        cases = select_cases(dev_dataset, case_ids=None, case_limit=None)
        ids = [c.case_id for c in cases]
        assert ids == sorted(ids)

    def test_case_limit(self, dev_dataset) -> None:
        cases = select_cases(dev_dataset, case_ids=None, case_limit=5)
        assert len(cases) == 5

    def test_case_ids_filter(self, dev_dataset) -> None:
        wanted = dev_dataset.cases[0].case_id
        cases = select_cases(dev_dataset, case_ids=[wanted], case_limit=None)
        assert [c.case_id for c in cases] == [wanted]

    def test_unknown_case_id_rejected(self, dev_dataset) -> None:
        with pytest.raises(ConfigurationError, match="unknown case ids"):
            select_cases(dev_dataset, case_ids=["nope-999"], case_limit=None)

    def test_zero_case_limit_rejected(self, dev_dataset) -> None:
        with pytest.raises(ConfigurationError, match="case-limit"):
            select_cases(dev_dataset, case_ids=None, case_limit=0)


# --------------------------------------------------------------------------- #
# runner CLI end-to-end (fake, offline)
# --------------------------------------------------------------------------- #
class TestRunnerCli:
    def _run(self, tmp_path: Path, *extra: str, environ: dict[str, str] | None = None) -> int:
        argv = [
            "--dataset",
            str(DEV_PATH),
            "--split",
            "dev",
            "--provider",
            "fake",
            "--case-limit",
            "2",
            "--output",
            str(tmp_path / "out"),
            *extra,
        ]
        return main(argv, environ or {})

    def test_parser_defaults(self) -> None:
        args = build_parser().parse_args(["--dataset", "d.json", "--output", "o"])
        assert args.provider == "fake"
        assert args.seed == 0
        assert "hybrid_full" in args.strategies

    def test_fake_run_end_to_end(self, tmp_path: Path) -> None:
        code = self._run(tmp_path)
        assert code == EXIT_OK
        out = tmp_path / "out"
        for name in ("results.json", "report.md", "error_cases.json", "run_manifest.json"):
            assert (out / name).exists(), f"missing {name}"

    def test_fake_report_marks_simulation(self, tmp_path: Path) -> None:
        self._run(tmp_path)
        report_md = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
        assert "仿真运行" in report_md
        results = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
        assert results["is_simulation"] is True
        for case_result in results["case_results"]:
            assert case_result["simulated"] is True

    def test_run_manifest_fields(self, tmp_path: Path) -> None:
        self._run(tmp_path, "--seed", "42")
        manifest = json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["seed"] == 42
        assert manifest["simulated"] is True
        assert manifest["total_cases"] == 2
        assert len(manifest["dataset_sha256"]) == 64
        assert manifest["failed_cases"] == []

    def test_no_secret_or_prompt_leakage_in_reports(self, tmp_path: Path) -> None:
        self._run(tmp_path)
        for name in ("results.json", "report.md", "error_cases.json"):
            text = (tmp_path / "out" / name).read_text(encoding="utf-8")
            assert "api_key" not in text.lower().replace("-", "_") or "LLM_API_KEY" not in text
            assert "You are" not in text  # no system prompt dumps
            assert "sk-" not in text

    def test_unknown_strategy_is_config_error(self, tmp_path: Path) -> None:
        code = self._run(tmp_path, "--strategies", "banana")
        assert code == EXIT_CONFIG_ERROR

    def test_split_mismatch_is_config_error(self, tmp_path: Path) -> None:
        argv = [
            "--dataset",
            str(DEV_PATH),
            "--split",
            "holdout",
            "--output",
            str(tmp_path / "out"),
        ]
        assert main(argv, {}) == EXIT_CONFIG_ERROR

    def test_real_provider_without_gate_is_config_error(self, tmp_path: Path) -> None:
        code = self._run(tmp_path, "--provider", "openai_compatible")
        assert code == EXIT_CONFIG_ERROR
        assert not (tmp_path / "out" / "results.json").exists()

    def test_real_provider_never_reads_ambient_env(self, tmp_path: Path) -> None:
        # even if ambient env carried the flag, main() must use the env we give it
        code = self._run(tmp_path, "--provider", "openai_compatible", environ={})
        assert code == EXIT_CONFIG_ERROR

    def test_resume_reuses_existing_results(self, tmp_path: Path) -> None:
        assert self._run(tmp_path, "--strategies", "deterministic_only") == EXIT_OK
        code = self._run(tmp_path, "--strategies", "deterministic_only", "--resume")
        assert code == EXIT_OK
        manifest = json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["skipped_cases"]) == 2  # both cases resumed

    def test_per_case_isolation_records_failure_and_continues(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_run = run_strategy
        calls = {"n": 0}

        async def flaky(name: str, case, ctx) -> StrategyResult:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("boom")
            return await real_run(name, case, ctx)

        monkeypatch.setattr(runner_mod, "run_strategy", flaky)
        code = self._run(tmp_path, "--strategies", "deterministic_only")
        assert code == EXIT_CASE_FAILURES
        manifest = json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["failed_cases"]) == 1
        assert len(manifest["success_cases"]) == 1
        errors = json.loads((tmp_path / "out" / "error_cases.json").read_text(encoding="utf-8"))
        assert any(e["error_type"] == "runtime_failure" and "boom" in e["detail"] for e in errors)

    def test_fail_fast_aborts(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        async def always_fail(name: str, case, ctx) -> StrategyResult:
            raise RuntimeError("boom")

        monkeypatch.setattr(runner_mod, "run_strategy", always_fail)
        with pytest.raises(RuntimeError, match="boom"):
            self._run(tmp_path, "--strategies", "deterministic_only", "--fail-fast")
