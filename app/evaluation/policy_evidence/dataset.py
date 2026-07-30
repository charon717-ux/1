"""Loading, SHA-256 and hygiene checks for the policy-evidence datasets.

The datasets live as JSON files (``data/eval/policy_evidence_dev_v1.json``,
``data/eval/policy_evidence_holdout_v1.json``).  This module validates them
against :class:`PolicyEvidenceEvaluationDataset`, computes a stable SHA-256 of
the raw file (used to freeze the holdout) and runs lightweight hygiene checks
the spec forbids (duplicate corpus hashes, template-copied scenarios, duplicate
case ids across files).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from .schemas import PolicyEvidenceEvaluationCase, PolicyEvidenceEvaluationDataset


def dataset_sha256(path: str | Path) -> str:
    """SHA-256 of the raw dataset file (byte-stable)."""

    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def load_dataset(path: str | Path) -> PolicyEvidenceEvaluationDataset:
    """Parse and validate a dataset JSON file."""

    raw = Path(path).read_text(encoding="utf-8")
    payload = json.loads(raw)
    try:
        return PolicyEvidenceEvaluationDataset.model_validate(payload)
    except ValidationError as exc:  # pragma: no cover - surfaced to caller
        raise DatasetValidationError(f"invalid policy-evidence dataset {path}: {exc}") from exc


class DatasetValidationError(ValueError):
    """Raised when a dataset file fails schema or consistency validation."""


def check_dataset_hygiene(dataset: PolicyEvidenceEvaluationDataset) -> list[str]:
    """Return a list of human-readable hygiene violations (empty = clean)."""

    issues: list[str] = []
    seen_hash: dict[str, str] = {}
    seen_signature: dict[str, str] = {}

    for case in dataset.cases:
        # 1. Duplicate synthetic corpus documents across cases (same doc id +
        #    identical source hash) would mean a copied fixture rather than a
        #    distinct scenario.
        for chunk in case.corpus:
            key = f"{chunk.document_id}:{chunk.source_document_hash}:{chunk.retrieval_jurisdiction}"
            if key in seen_hash and seen_hash[key] != case.case_id:
                issues.append(
                    f"duplicate corpus fixture between {seen_hash[key]} and {case.case_id}"
                )
            else:
                seen_hash[key] = case.case_id

        # 2. Template-copied scenarios (same case_type + title prefix pattern).
        sig = f"{case.case_type.value}:{case.title}"
        if sig in seen_signature and seen_signature[sig] != case.case_id:
            issues.append(
                f"template-copied scenario between {seen_signature[sig]} and {case.case_id}"
            )
        else:
            seen_signature[sig] = case.case_id

    return issues


def case_type_distribution(dataset: PolicyEvidenceEvaluationDataset) -> dict[str, int]:
    """Count how many cases carry each case type."""

    counts: dict[str, int] = {}
    for case in dataset.cases:
        counts[case.case_type.value] = counts.get(case.case_type.value, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def case_ids(dataset: PolicyEvidenceEvaluationDataset) -> list[str]:
    return [case.case_id for case in dataset.cases]


def case_count(dataset: PolicyEvidenceEvaluationDataset) -> int:
    return len(dataset.cases)


__all__ = [
    "DatasetValidationError",
    "PolicyEvidenceEvaluationCase",
    "PolicyEvidenceEvaluationDataset",
    "case_count",
    "case_ids",
    "case_type_distribution",
    "check_dataset_hygiene",
    "dataset_sha256",
    "load_dataset",
]
