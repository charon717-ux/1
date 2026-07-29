from __future__ import annotations

from pathlib import Path
from uuid import UUID

from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.reporting import read_json_report, write_json_report
from app.evaluation.runner import EvaluationRunner
from app.schemas.evaluation import EvaluationReport


class EvaluationService:
    def __init__(
        self,
        *,
        dataset_path: Path,
        baseline_report_path: Path,
        artifact_directory: Path,
    ) -> None:
        self._dataset_path = dataset_path
        self._baseline_report_path = baseline_report_path
        self._artifact_directory = artifact_directory

    async def run(self) -> EvaluationReport:
        report = await EvaluationRunner().run(load_evaluation_dataset(self._dataset_path))
        write_json_report(report, self._artifact_directory / f"{report.run_id}.json")
        write_json_report(report, self._artifact_directory / "latest.json")
        return report

    async def latest(self) -> EvaluationReport:
        latest = self._artifact_directory / "latest.json"
        if latest.exists():
            return read_json_report(latest)
        if self._baseline_report_path.exists():
            return read_json_report(self._baseline_report_path)
        raise FileNotFoundError("No evaluation report has been generated")

    async def get(self, run_id: UUID) -> EvaluationReport | None:
        artifact = self._artifact_directory / f"{run_id}.json"
        if artifact.exists():
            return read_json_report(artifact)
        if self._baseline_report_path.exists():
            baseline = read_json_report(self._baseline_report_path)
            if baseline.run_id == run_id:
                return baseline
        return None
