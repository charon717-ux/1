from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.evaluation.dataset import load_evaluation_dataset
from app.evaluation.reporting import write_json_report, write_markdown_report
from app.evaluation.runner import EvaluationRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the deterministic phase 7 evaluation")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    return parser


async def _run(args: argparse.Namespace) -> int:
    report = await EvaluationRunner().run(load_evaluation_dataset(args.dataset))
    write_json_report(report, args.json_output)
    write_markdown_report(report, args.markdown_output)
    print(
        f"evaluation run {report.run_id}: {report.passed_cases}/{report.total_cases} "
        f"cases, readiness={report.readiness}"
    )
    return 0 if report.readiness == "ready" else 1


def main() -> int:
    return asyncio.run(_run(build_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
