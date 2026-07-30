"""Tests for the Phase 4A policy-evidence evaluation harness (task #69 / #74 / #75).

These tests lock in the honest invariant that the *real* SearchPolicyEvidenceTool
output matches the self-contained expectations declared in the dev/holdout
datasets.  They intentionally do NOT mock the tool: under the offline Fake
provider the retrieval strategies are fully deterministic and need no model.  A
regression in the tool's applicability logic will surface here as a metric drop.

Coverage:
* dataset loading, hygiene, all-24-CaseType coverage, frozen holdout SHA-256;
* generator determinism (byte-identical re-generation);
* retrieval_without_applicability and retrieval_with_applicability match the
  declared expected outcome for every dev case;
* a single hybrid integration smoke run (tool registration + evidence review);
* the runner refuses a modified (un-frozen) holdout split.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

from app.evaluation.policy_evidence.dataset import (
    check_dataset_hygiene,
    dataset_sha256,
    load_dataset,
)
from app.evaluation.policy_evidence.schemas import (
    CaseType,
    PolicyEvidenceEvaluationDataset,
    Split,
)
from app.evaluation.policy_evidence.strategies import run_strategy
from scripts.generate_policy_evidence_dataset import _build_split

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "eval"
DEV_PATH = DATA_DIR / "policy_evidence_dev_v1.json"
HOLDOUT_PATH = DATA_DIR / "policy_evidence_holdout_v1.json"
HOLDOUT_SHA = DATA_DIR / "policy_evidence_holdout_v1.sha256"


def _load_dev() -> PolicyEvidenceEvaluationDataset:
    assert DEV_PATH.exists(), f"missing dataset: {DEV_PATH}"
    return load_dataset(DEV_PATH)


def _load_holdout() -> PolicyEvidenceEvaluationDataset:
    assert HOLDOUT_PATH.exists(), f"missing dataset: {HOLDOUT_PATH}"
    return load_dataset(HOLDOUT_PATH)


# --------------------------------------------------------------------------- #
# Dataset integrity
# --------------------------------------------------------------------------- #
def test_dev_dataset_minimum_size_and_case_types() -> None:
    ds = _load_dev()
    assert len(ds.cases) >= 30
    covered = {c.case_type for c in ds.cases}
    assert covered == set(CaseType), f"missing case types: {set(CaseType) - covered}"


def test_holdout_dataset_minimum_size_and_case_types() -> None:
    ds = _load_holdout()
    assert len(ds.cases) >= 40
    covered = {c.case_type for c in ds.cases}
    assert covered == set(CaseType), f"missing case types: {set(CaseType) - covered}"


def test_dev_and_holdout_hygiene_clean() -> None:
    for ds in (_load_dev(), _load_holdout()):
        assert check_dataset_hygiene(ds) == [], "dataset hygiene violations"


def test_holdout_sha256_matches_frozen_manifest() -> None:
    assert HOLDOUT_SHA.exists(), f"missing freeze manifest: {HOLDOUT_SHA}"
    expected = HOLDOUT_SHA.read_text(encoding="utf-8").strip()
    assert dataset_sha256(HOLDOUT_PATH) == expected


def test_case_ids_unique_within_dataset() -> None:
    for ds in (_load_dev(), _load_holdout()):
        ids = [c.case_id for c in ds.cases]
        assert len(ids) == len(set(ids)), "duplicate case ids in dataset"


# --------------------------------------------------------------------------- #
# Generator determinism
# --------------------------------------------------------------------------- #
def test_generator_produces_deterministic_datasets() -> None:
    """Building the same split twice yields byte-identical model JSON."""

    first = _build_split(Split.DEV, total=30).model_dump_json()
    second = _build_split(Split.DEV, total=30).model_dump_json()
    assert first == second, "generator is not deterministic"
    holdout_first = _build_split(Split.HOLDOUT, total=44).model_dump_json()
    holdout_second = _build_split(Split.HOLDOUT, total=44).model_dump_json()
    assert holdout_first == holdout_second, "holdout generator is not deterministic"


# --------------------------------------------------------------------------- #
# Retrieval strategies match the declared expectations (real tool, no mock)
# --------------------------------------------------------------------------- #
def test_retrieval_without_applicability_matches_expected() -> None:
    ds = _load_dev()
    for case in ds.cases:
        result = asyncio.run(run_strategy("retrieval_without_applicability", case))
        exp = case.expected
        assert result.status == exp.status, (
            f"{case.case_id}: status {result.status} != expected {exp.status}"
        )
        assert result.hit_count == exp.hit_count, (
            f"{case.case_id}: hit_count {result.hit_count} != expected {exp.hit_count}"
        )


def test_retrieval_with_applicability_matches_expected() -> None:
    ds = _load_dev()
    for case in ds.cases:
        result = asyncio.run(run_strategy("retrieval_with_applicability", case))
        wp = case.expected.with_provider
        if wp is None:
            continue
        assert result.policy_evidence_count == wp.policy_evidence_count, (
            f"{case.case_id}: pe_count {result.policy_evidence_count}"
            f" != expected {wp.policy_evidence_count}"
        )
        assert result.has_applicable_evidence == wp.has_applicable_evidence, (
            f"{case.case_id}: has_applicable_evidence mismatch"
        )
        if wp.applicability_summary is not None:
            assert dict(result.applicability_summary or {}) == dict(wp.applicability_summary), (
                f"{case.case_id}: applicability_summary mismatch"
            )
        if wp.rejection_reasons is not None:
            assert sorted(result.rejection_reasons or []) == sorted(wp.rejection_reasons), (
                f"{case.case_id}: rejection_reasons mismatch"
            )


# --------------------------------------------------------------------------- #
# Hybrid integration smoke (one case, offline Fake)
# --------------------------------------------------------------------------- #
def test_hybrid_full_evidence_review_registers_tool_and_runs() -> None:
    ds = _load_dev()
    case = next(c for c in ds.cases if c.case_type is CaseType.APPLICABLE_SUPPORTED)
    result = asyncio.run(run_strategy("hybrid_full_evidence_review", case))
    assert result.tool_registered is True
    assert result.evidence_review_present is True
    assert result.simulated is True


# --------------------------------------------------------------------------- #
# Runner gating: refuse a modified (un-frozen) holdout
# --------------------------------------------------------------------------- #
def test_runner_refuses_modified_holdout(tmp_path: Path) -> None:
    copied = tmp_path / "policy_evidence_holdout_v1.json"
    shutil.copy(HOLDOUT_PATH, copied)
    # Tamper with the freeze manifest in the same dir so it no longer matches
    # the computed dataset SHA-256. The runner reads the manifest from the
    # dataset's parent directory.
    manifest = tmp_path / "policy_evidence_holdout_v1.sha256"
    manifest.write_text("0" * 64 + "\n", encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.evaluation.policy_evidence.runner",
            "--dataset",
            str(copied),
            "--split",
            "holdout",
            "--provider",
            "fake",
            "--output",
            str(tmp_path / "out"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
    )
    # Configuration / gating error => exit code 2, nothing was run.
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "holdout" in (proc.stderr or "").lower() or "frozen" in (proc.stderr or "").lower()
