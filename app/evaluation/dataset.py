from __future__ import annotations

import json
from pathlib import Path

from app.schemas.evaluation import EvaluationDataset


def load_evaluation_dataset(path: Path) -> EvaluationDataset:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return EvaluationDataset.model_validate(payload)
