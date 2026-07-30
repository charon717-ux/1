"""CLI runner for the four-baseline policy-evidence evaluation (Phase 4A).

Usage (module form)::

    python -m app.evaluation.policy_evidence.runner \\
        --dataset data/eval/policy_evidence_dev_v1.json \\
        --strategies \
            retrieval_without_applicability,retrieval_with_applicability, \
            hybrid_without_evidence_review,hybrid_full_evidence_review \\
        --provider fake \\
        --output artifacts/evaluation/policy-evidence/dev-fake

Safety properties:

* ``--provider fake`` (default) is fully offline and deterministic -- no
  network access, no cost, no API keys required.
* Any real provider is refused up-front (the harness only ships a Fake /
  in-memory knowledge service; a real evaluation requires an authorized
  provider + corpus which is out of scope for this offline harness).
* Per-(case, strategy) isolation: an unexpected exception is recorded as a
  failed case and the run continues, unless ``--fail-fast``.
* The holdout split is *frozen*: a run on the holdout verifies the dataset file
  SHA-256 against the committed ``policy_evidence_holdout_v1.sha256`` manifest
  and refuses to proceed if it changed.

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

from .dataset import dataset_sha256, load_dataset
from .metrics import compute_strategy_metrics
from .reporting import write_all_reports
from .schemas import (
    PolicyEvidenceCaseMatch,
    PolicyEvidenceErrorCase,
    PolicyEvidenceEvaluationCase,
    PolicyEvidenceEvaluationDataset,
    PolicyEvidenceEvaluationReport,
    PolicyEvidenceRunManifest,
    PolicyEvidenceStrategyResult,
)
from .strategies import known_strategies, run_strategy

KNOWN_STRATEGIES = known_strategies()
EXIT_OK = 0
EXIT_CASE_FAILURES = 1
EXIT_CONFIG_ERROR = 2


class ConfigurationError(Exception):
    """Raised for CLI / gating problems before any case runs."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evaluate_policy_evidence",
        description="Run the four-baseline policy-evidence evaluation (Phase 4A).",
    )
    parser.add_argument("--dataset", required=True, help="dataset JSON path")
    parser.add_argument("--split", default=None, help="expected split (dev/holdout); verified")
    parser.add_argument(
        "--strategies",
        default=",".join(KNOWN_STRATEGIES),
        help="comma separated strategy names",
    )
    parser.add_argument("--provider", default="fake", help="'fake' (offline) only")
    parser.add_argument("--model", default="fake-deterministic-v1")
    parser.add_argument("--case-limit", type=int, default=None)
    parser.add_argument("--case-ids", default=None, help="comma separated case ids to run")
    parser.add_argument("--output", required=True, help="output directory")
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    return parser


def check_provider_gate(provider: str) -> None:
    """Refuse any non-fake provider: the offline harness only ships a Fake service."""

    if provider != "fake":
        raise ConfigurationError(
            "only 'fake' (offline, in-memory) is supported by this harness; "
            "real provider evaluation is out of scope and refused"
        )


def _frozen_holdout_sha(dataset_path: Path) -> str | None:
    sidecar = dataset_path.parent / "policy_evidence_holdout_v1.sha256"
    if sidecar.exists():
        return sidecar.read_text(encoding="utf-8").strip()
    return None


def _verify_frozen_holdout(dataset_path: Path, split: str, sha: str) -> None:
    if split != "holdout":
        return
    frozen = _frozen_holdout_sha(dataset_path)
    if frozen is None:
        return  # not yet frozen; generation step will create the manifest
    if frozen != sha:
        raise ConfigurationError(
            f"holdout dataset SHA-256 changed: expected {frozen}, got {sha}; "
            "the holdout is frozen and must not be edited"
        )


def select_cases(
    dataset: PolicyEvidenceEvaluationDataset,
    *,
    case_ids: list[str] | None,
    case_limit: int | None,
) -> list[PolicyEvidenceEvaluationCase]:
    cases = sorted(dataset.cases, key=lambda c: c.case_id)
    if case_ids:
        wanted = set(case_ids)
        unknown = wanted - {c.case_id for c in cases}
        if unknown:
            raise ConfigurationError(f"unknown case ids: {sorted(unknown)}")
        cases = [c for c in cases if c.case_id in wanted]
    if case_limit is not None:
        if case_limit < 1:
            raise ConfigurationError("--case-limit must be >= 1")
        cases = cases[:case_limit]
    return cases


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
    return out.stdout.strip() or None


def _case_result_path(output_dir: Path, strategy: str, case_id: str) -> Path:
    return output_dir / "case_results" / strategy / f"{case_id}.json"


def _load_resumed(path: Path) -> PolicyEvidenceStrategyResult | None:
    try:
        return PolicyEvidenceStrategyResult.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ensure_output_dir(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)


def _try_resume(result_path: Path) -> PolicyEvidenceStrategyResult | None:
    if not result_path.exists():
        return None
    return _load_resumed(result_path)


def _save_result(result_path: Path, result: PolicyEvidenceStrategyResult) -> None:
    result_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = result_path.with_suffix(".json.tmp")
    tmp.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(result_path)


def _save_manifest(output_dir: Path, manifest: PolicyEvidenceRunManifest) -> None:
    manifest_path = output_dir / "run_manifest.json"
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(manifest_path)


async def run_evaluation(args: argparse.Namespace, environ: dict[str, str]) -> int:
    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    unknown = [s for s in strategies if s not in KNOWN_STRATEGIES]
    if unknown:
        raise ConfigurationError(f"unknown strategies: {unknown}; known: {list(KNOWN_STRATEGIES)}")
    check_provider_gate(args.provider)

    dataset_path = Path(args.dataset)
    dataset = load_dataset(dataset_path)
    if args.split is not None and dataset.split.value != args.split:
        raise ConfigurationError(
            f"--split {args.split} does not match dataset file split {dataset.split.value}"
        )
    sha256 = dataset_sha256(dataset_path)
    _verify_frozen_holdout(dataset_path, dataset.split.value, sha256)

    case_ids = [c.strip() for c in args.case_ids.split(",") if c.strip()] if args.case_ids else None
    cases = select_cases(dataset, case_ids=case_ids, case_limit=args.case_limit)

    output_dir = Path(args.output)
    _ensure_output_dir(output_dir)

    run_id = f"pol-ev-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    started_at = datetime.now(UTC)

    cases_by_id = {c.case_id: c for c in cases}
    all_results: list[PolicyEvidenceStrategyResult] = []
    success_cases: list[str] = []
    failed_cases: list[str] = []
    skipped_cases: list[str] = []
    runtime_errors: list[PolicyEvidenceErrorCase] = []

    for case in cases:
        case_failed = False
        for strategy in strategies:
            result_path = _case_result_path(output_dir, strategy, case.case_id)
            if args.resume:
                resumed = _try_resume(result_path)
                if resumed is not None:
                    all_results.append(resumed)
                    skipped_cases.append(f"{strategy}::{case.case_id}")
                    continue
            try:
                result = await run_strategy(strategy, case)
            except Exception as exc:  # noqa: BLE001 - per-case isolation by design
                case_failed = True
                runtime_errors.append(
                    PolicyEvidenceErrorCase(
                        strategy=strategy,
                        case_id=case.case_id,
                        case_type=case.case_type.value,
                        error_type="RUNTIME_FAILURE",
                        detail=f"{type(exc).__name__}: {exc}"[:2000],
                        expected=None,
                        predicted=None,
                    )
                )
                if args.fail_fast:
                    failed_cases.append(case.case_id)
                    raise
                continue
            _save_result(result_path, result)
            all_results.append(result)
        if case_failed:
            failed_cases.append(case.case_id)
        else:
            success_cases.append(case.case_id)

    metrics: dict[str, object] = {}
    all_matches: list[PolicyEvidenceCaseMatch] = []
    error_cases: list[PolicyEvidenceErrorCase] = list(runtime_errors)
    for strategy in strategies:
        strategy_results = [r for r in all_results if r.strategy == strategy]
        strategy_metrics, strategy_errors, matches = compute_strategy_metrics(
            cases_by_id, strategy_results
        )
        metrics[strategy] = strategy_metrics
        error_cases.extend(strategy_errors)
        all_matches.extend(matches)

    frozen = _frozen_holdout_sha(dataset_path) if dataset.split.value == "holdout" else None
    manifest = PolicyEvidenceRunManifest(
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        dataset_path=str(dataset_path),
        dataset_split=dataset.split.value,
        dataset_sha256=sha256,
        frozen_holdout_sha256=frozen,
        strategies=strategies,
        provider=args.provider,
        model=args.model,
        simulated=True,
        total_cases=len(cases),
        success_cases=success_cases,
        failed_cases=failed_cases,
        skipped_cases=skipped_cases,
    )
    report = PolicyEvidenceEvaluationReport(
        run_id=run_id,
        dataset_version=dataset.version,
        dataset_split=dataset.split.value,
        dataset_sha256=sha256,
        is_simulation=True,
        provider=args.provider,
        model=args.model,
        generated_at=datetime.now(UTC),
        honesty_status="engineering_complete_real_policy_evaluation_pending",
        strategies=strategies,
        case_results=sorted(all_results, key=lambda r: (r.strategy, r.case_id)),
        case_matches=all_matches,
        metrics={k: v for k, v in metrics.items()},
        error_cases=error_cases,
        manifest=manifest,
    )
    paths = write_all_reports(report, output_dir)
    _save_manifest(output_dir, manifest)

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
