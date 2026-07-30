"""CLI runner for the four-baseline semantic-conflict evaluation.

Usage (module form)::

    python -m scripts.evaluate_semantic_conflicts \
        --dataset data/eval/semantic_conflicts_dev_v1.json \
        --strategies deterministic_only,llm_direct,hybrid_without_evidence_review,hybrid_full \
        --provider fake \
        --output artifacts/evaluation/semantic-conflicts-v1/dev-fake

Safety properties:

* ``--provider fake`` (default) is fully offline and deterministic — no
  network access, no cost, no API keys required.
* Any real provider requires **all** of: ``--provider`` naming the real
  provider, environment variable ``ALLOW_PAID_EVALUATION=1`` and complete
  provider configuration (API base + key).  Missing any of these aborts the
  run with a non-zero exit code before a single case executes.
* Per-case isolation: an unexpected exception in one (case, strategy) run is
  recorded as a failed case and the run continues, unless ``--fail-fast``.
* ``--resume`` reuses per-case results already present in the output
  directory's ``case_results/`` folder.

Exit codes: 0 = success (all cases ran), 1 = at least one failed case,
2 = configuration / gating error (nothing was run).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.semantic_conflicts.dataset import dataset_sha256, load_dataset
from app.evaluation.semantic_conflicts.metrics import compute_strategy_metrics
from app.evaluation.semantic_conflicts.normalize import build_case_inputs
from app.evaluation.semantic_conflicts.reporting import write_all_reports
from app.evaluation.semantic_conflicts.schemas import (
    ErrorCase,
    ErrorCaseType,
    EvaluationReport,
    RunManifest,
    SemanticEvaluationCase,
    SemanticEvaluationDataset,
    StrategyResult,
)
from app.evaluation.semantic_conflicts.strategies import (
    _STRATEGY_RUNNERS,
    build_strategy_context,
    make_fake_llm_client,
    run_strategy,
)
from app.llm.base import LLMClient

KNOWN_STRATEGIES = tuple(_STRATEGY_RUNNERS)
EXIT_OK = 0
EXIT_CASE_FAILURES = 1
EXIT_CONFIG_ERROR = 2


class ConfigurationError(Exception):
    """Raised for CLI / gating problems before any case runs."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evaluate_semantic_conflicts",
        description="Run the four-baseline semantic conflict evaluation.",
    )
    parser.add_argument("--dataset", required=True, help="dataset JSON path")
    parser.add_argument(
        "--split", default=None, help="expected split (dev/holdout); verified against the file"
    )
    parser.add_argument(
        "--strategies",
        default=",".join(KNOWN_STRATEGIES),
        help="comma separated strategy names",
    )
    parser.add_argument(
        "--provider", default="fake", help="'fake' (offline) or a real provider name"
    )
    parser.add_argument("--model", default="fake-deterministic-v1")
    parser.add_argument("--case-limit", type=int, default=None)
    parser.add_argument("--case-ids", default=None, help="comma separated case ids to run")
    parser.add_argument("--output", required=True, help="output directory")
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--paid-token-budget", type=int, default=0)
    parser.add_argument("--paid-call-limit", type=int, default=0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    return parser


def check_provider_gate(provider: str, environ: dict[str, str]) -> None:
    """Refuse real providers unless the paid-evaluation gate is fully open."""

    if provider == "fake":
        return
    if environ.get("ALLOW_PAID_EVALUATION") != "1":
        raise ConfigurationError(
            "real provider requested but ALLOW_PAID_EVALUATION is not '1'; "
            "refusing to spend money without explicit authorization"
        )
    if not environ.get("LLM_API_BASE") or not environ.get("LLM_API_KEY"):
        raise ConfigurationError(
            "real provider requested but LLM_API_BASE / LLM_API_KEY are not configured "
            "(SEMANTIC_PROVIDER_NOT_CONFIGURED)"
        )


def select_cases(
    dataset: SemanticEvaluationDataset,
    *,
    case_ids: list[str] | None,
    case_limit: int | None,
) -> list[SemanticEvaluationCase]:
    cases = sorted(dataset.cases, key=lambda case: case.case_id)  # stable order
    if case_ids:
        wanted = set(case_ids)
        unknown = wanted - {case.case_id for case in cases}
        if unknown:
            raise ConfigurationError(f"unknown case ids: {sorted(unknown)}")
        cases = [case for case in cases if case.case_id in wanted]
    if case_limit is not None:
        if case_limit < 1:
            raise ConfigurationError("--case-limit must be >= 1")
        cases = cases[:case_limit]
    return cases


def _case_result_path(output_dir: Path, strategy: str, case_id: str) -> Path:
    return output_dir / "case_results" / strategy / f"{case_id}.json"


def _load_resumed_result(path: Path) -> StrategyResult | None:
    try:
        return StrategyResult.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _current_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError:
        return None
    commit = out.stdout.strip()
    return commit or None


async def run_evaluation(args: argparse.Namespace, environ: dict[str, str]) -> int:
    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    unknown = [s for s in strategies if s not in KNOWN_STRATEGIES]
    if unknown:
        raise ConfigurationError(f"unknown strategies: {unknown}; known: {list(KNOWN_STRATEGIES)}")
    check_provider_gate(args.provider, environ)

    dataset_path = Path(args.dataset)
    dataset = load_dataset(dataset_path)
    if args.split is not None and dataset.split.value != args.split:
        raise ConfigurationError(
            f"--split {args.split} does not match dataset file split {dataset.split.value}"
        )
    case_ids = [c.strip() for c in args.case_ids.split(",") if c.strip()] if args.case_ids else None
    cases = select_cases(dataset, case_ids=case_ids, case_limit=args.case_limit)

    if args.provider != "fake":
        # Paid budgets are enforced up-front: never start more cases than the
        # call limit allows.  (Fake runs ignore these limits — zero cost.)
        if args.paid_call_limit <= 0:
            raise ConfigurationError("real provider runs require a positive --paid-call-limit")

    output_dir = Path(args.output)
    # Offline CLI runner: blocking filesystem IO is acceptable here.
    output_dir.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240

    llm_client: LLMClient
    if args.provider == "fake":
        llm_client = make_fake_llm_client()
        simulated = True
    else:  # pragma: no cover - real provider path is gated and untested offline
        from pydantic import SecretStr

        from app.llm.openai_compatible import OpenAICompatibleLLMClient

        llm_client = OpenAICompatibleLLMClient(
            api_base=environ["LLM_API_BASE"],
            api_key=SecretStr(environ["LLM_API_KEY"]).get_secret_value(),
            model_name=args.model,
        )
        simulated = False

    run_id = f"semconf-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    started_at = datetime.now(UTC)
    sha256 = dataset_sha256(dataset_path)

    all_results: list[StrategyResult] = []
    success_cases: list[str] = []
    failed_cases: list[str] = []
    skipped_cases: list[str] = []
    runtime_errors: list[ErrorCase] = []
    paid_calls_used = 0

    for case in cases:
        normalized, id_map = build_case_inputs(case)
        case_failed = False
        for strategy in strategies:
            result_path = _case_result_path(output_dir, strategy, case.case_id)
            if args.resume and result_path.exists():
                resumed = _load_resumed_result(result_path)
                if resumed is not None:
                    all_results.append(resumed)
                    skipped_cases.append(f"{strategy}::{case.case_id}")
                    continue
            if args.provider != "fake" and paid_calls_used >= args.paid_call_limit:
                skipped_cases.append(f"{strategy}::{case.case_id} (paid budget)")
                continue
            ctx = build_strategy_context(
                case,
                normalized=normalized,
                id_map=id_map,
                llm_client=llm_client,
                provider=args.provider,
                model=args.model,
                simulated=simulated,
            )
            try:
                result = await run_strategy(strategy, case, ctx)
            except Exception as exc:  # noqa: BLE001 - per-case isolation by design
                case_failed = True
                runtime_errors.append(
                    ErrorCase(
                        strategy=strategy,
                        case_id=case.case_id,
                        error_type=ErrorCaseType.RUNTIME_FAILURE,
                        detail=f"{type(exc).__name__}: {exc}"[:2000],
                        predicted=None,
                        expected=None,
                    )
                )
                if args.fail_fast:
                    failed_cases.append(case.case_id)
                    raise
                continue
            if args.provider != "fake":
                paid_calls_used += result.llm_calls_used
            result_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = result_path.with_suffix(".json.tmp")
            tmp.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            os.replace(tmp, result_path)
            all_results.append(result)
        if case_failed:
            failed_cases.append(case.case_id)
        else:
            success_cases.append(case.case_id)

    metrics = {}
    error_cases: list[ErrorCase] = list(runtime_errors)
    for strategy in strategies:
        strategy_results = [r for r in all_results if r.strategy == strategy]
        strategy_metrics, strategy_errors = compute_strategy_metrics(cases, strategy_results)
        metrics[strategy] = strategy_metrics
        error_cases.extend(strategy_errors)

    manifest = RunManifest(
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        dataset_path=str(dataset_path),
        dataset_split=dataset.split.value,
        dataset_sha256=sha256,
        strategies=strategies,
        provider=args.provider,
        model=args.model,
        prompt_version=next((r.prompt_version for r in all_results if r.prompt_version), None),
        code_commit=_current_commit(),
        simulated=simulated,
        seed=args.seed,
        total_cases=len(cases),
        success_cases=success_cases,
        failed_cases=failed_cases,
        skipped_cases=skipped_cases,
        budget_skipped_cases=[s for s in skipped_cases if "paid budget" in s],
    )
    report = EvaluationReport(
        run_id=run_id,
        dataset_version=dataset.version,
        dataset_split=dataset.split.value,
        dataset_sha256=sha256,
        is_simulation=simulated,
        provider=args.provider,
        model=args.model,
        prompt_version=manifest.prompt_version,
        code_commit=manifest.code_commit,
        generated_at=datetime.now(UTC),
        strategies=strategies,
        case_results=sorted(all_results, key=lambda r: (r.strategy, r.case_id)),
        metrics=metrics,
        error_cases=error_cases,
        manifest=manifest,
    )
    paths = write_all_reports(report, output_dir)
    manifest_path = output_dir / "run_manifest.json"
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, manifest_path)

    print(f"run_id={run_id}")
    print(f"cases={len(cases)} success={len(success_cases)} failed={len(failed_cases)}")
    for name, path in paths.items():
        print(f"{name}: {path}")
    return EXIT_CASE_FAILURES if failed_cases else EXIT_OK


def main(argv: list[str] | None = None, environ: dict[str, str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    env = dict(os.environ) if environ is None else environ
    try:
        return asyncio.run(run_evaluation(args, env))
    except ConfigurationError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
