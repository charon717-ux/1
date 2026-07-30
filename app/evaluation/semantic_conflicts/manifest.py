"""Holdout freeze manifest.

The holdout dataset is frozen by recording its SHA-256 (over the raw bytes),
version, case/requirement counts and tag distribution into
``artifacts/evaluation/semantic-conflicts-v1/holdout-manifest.json``.

Any later modification of the holdout file changes its hash and is caught by
the regression test that re-computes the hash and compares it against the
frozen manifest.  Tuning prompts or code against the holdout set is a
protocol violation; the manifest makes silent edits detectable.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.semantic_conflicts.dataset import (
    dataset_sha256,
    load_dataset,
    requirement_count,
    tag_distribution,
)

HOLDOUT_MANIFEST_PATH = Path("artifacts/evaluation/semantic-conflicts-v1/holdout-manifest.json")


def build_freeze_manifest(dataset_path: str | Path) -> dict[str, object]:
    path = Path(dataset_path)
    dataset = load_dataset(path)
    return {
        "dataset_path": path.as_posix(),
        "dataset_version": dataset.version,
        "split": dataset.split.value,
        "sha256": dataset_sha256(path),
        "frozen_at": datetime.now(UTC).isoformat(),
        "case_count": len(dataset.cases),
        "requirement_count": requirement_count(dataset),
        "tag_distribution": tag_distribution(dataset),
        "policy": (
            "holdout is frozen: no prompt tuning, no re-labeling, no case deletion; "
            "any byte change invalidates this manifest"
        ),
    }


def write_freeze_manifest(
    dataset_path: str | Path, manifest_path: str | Path = HOLDOUT_MANIFEST_PATH
) -> Path:
    manifest = build_freeze_manifest(dataset_path)
    out = Path(manifest_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    return out


def verify_frozen_holdout(
    dataset_path: str | Path, manifest_path: str | Path = HOLDOUT_MANIFEST_PATH
) -> list[str]:
    """Return a list of mismatches between the manifest and the current file."""

    problems: list[str] = []
    manifest_file = Path(manifest_path)
    if not manifest_file.exists():
        return [f"manifest missing: {manifest_file}"]
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    actual_hash = dataset_sha256(dataset_path)
    if manifest.get("sha256") != actual_hash:
        problems.append(
            f"holdout hash mismatch: manifest={manifest.get('sha256')} actual={actual_hash}"
        )
    dataset = load_dataset(dataset_path)
    if manifest.get("case_count") != len(dataset.cases):
        problems.append("holdout case count changed")
    if manifest.get("requirement_count") != requirement_count(dataset):
        problems.append("holdout requirement count changed")
    return problems
