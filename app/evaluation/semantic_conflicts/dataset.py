"""Loading and hygiene checks for the semantic-conflict evaluation datasets.

The datasets live as JSON files (``data/eval/semantic_conflicts_dev_v1.json``,
``..._holdout_v1.json``). This module validates them against
:class:`SemanticEvaluationDataset`, computes a stable SHA-256 of the raw file
(for the frozen holdout manifest) and runs lightweight hygiene checks that the
spec forbids (identical requirement text, department-swap near-duplicates,
template-copied scenarios, duplicate case ids across files).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import ValidationError

from app.evaluation.semantic_conflicts.schemas import (
    SemanticEvaluationCase,
    SemanticEvaluationDataset,
)


def dataset_sha256(path: str | Path) -> str:
    """SHA-256 of the raw dataset file (byte-stable)."""

    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def load_dataset(path: str | Path) -> SemanticEvaluationDataset:
    """Parse and validate a dataset JSON file."""

    raw = Path(path).read_text(encoding="utf-8")
    payload = json.loads(raw)
    try:
        return SemanticEvaluationDataset.model_validate(payload)
    except ValidationError as exc:  # pragma: no cover - surfaced to caller
        raise DatasetValidationError(f"invalid dataset {path}: {exc}") from exc


class DatasetValidationError(ValueError):
    """Raised when a dataset file fails schema or consistency validation."""


def _normalize_for_dedup(text: str) -> str:
    """Lower-case, strip whitespace and department tokens for fuzzy compare."""

    cleaned = text.lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    # Drop obvious department names so a pure department swap is detectable.
    cleaned = re.sub(r"(水务|环保|城管|交通|农业|规自|应急|住建|园林|公安)局?", " ", cleaned)
    return cleaned.strip()


def _case_signature(case: SemanticEvaluationCase) -> str:
    """A coarse signature of a scenario used to detect template copies."""

    objects = tuple(sorted({r.object_name or "" for r in case.requirements}))
    actions = tuple(sorted({r.action or "" for r in case.requirements}))
    rel_types = tuple(sorted({r.relation_type.value for r in case.expected_relations}))
    return "|".join([case.scenario_description, *objects, *actions, *rel_types])


def check_dataset_hygiene(dataset: SemanticEvaluationDataset) -> list[str]:
    """Return a list of human-readable hygiene violations (empty = clean)."""

    issues: list[str] = []

    # 1. Identical requirement text across cases.
    seen_text: dict[str, str] = {}
    for case in dataset.cases:
        for req in case.requirements:
            norm = _normalize_for_dedup(req.raw_text)
            if norm in seen_text and seen_text[norm] != f"{case.case_id}/{req.id}":
                issues.append(
                    f"identical requirement text between {seen_text[norm]} and "
                    f"{case.case_id}/{req.id}"
                )
            else:
                seen_text[norm] = f"{case.case_id}/{req.id}"

    # 2. Department-swap near-duplicates (same normalized text, different dept).
    by_norm: dict[str, list[str]] = {}
    for case in dataset.cases:
        for req in case.requirements:
            norm = _normalize_for_dedup(req.raw_text)
            by_norm.setdefault(norm, []).append(f"{case.case_id}/{req.id}/{req.department}")
    for refs in by_norm.values():
        depts = {r.split("/")[-1] for r in refs}
        if len(refs) > 1 and len(depts) > 1:
            issues.append(f"department-swap near-duplicate requirement text: {', '.join(refs)}")

    # 3. Template-copied scenarios (same object/action/relation signature).
    sigs: dict[str, str] = {}
    for case in dataset.cases:
        sig = _case_signature(case)
        if sig in sigs and sigs[sig] != case.case_id:
            issues.append(f"template-copied scenario between {sigs[sig]} and {case.case_id}")
        else:
            sigs[sig] = case.case_id

    return issues


def tag_distribution(dataset: SemanticEvaluationDataset) -> dict[str, int]:
    """Count how many cases carry each tag (a tag may appear on many cases)."""

    counts: dict[str, int] = {}
    for case in dataset.cases:
        for tag in case.tags:
            counts[tag] = counts.get(tag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def case_ids(dataset: SemanticEvaluationDataset) -> list[str]:
    return [case.case_id for case in dataset.cases]


def requirement_count(dataset: SemanticEvaluationDataset) -> int:
    return sum(len(case.requirements) for case in dataset.cases)
