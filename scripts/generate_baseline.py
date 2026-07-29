"""Generate a frozen phase-1 baseline manifest and report.

Collects environment metadata, runs the offline Fake-provider evaluation,
records test results, and writes a machine-readable manifest plus a
human-readable Markdown report. Never calls paid APIs.

Usage:
    python -m scripts.generate_baseline [--output-dir PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe")
NPM = "npm.cmd" if platform.system() == "Windows" else "npm"


def _run(command: list[str], cwd: Path, timeout: int = 300) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )
        output = "\n".join(p for p in (completed.stdout, completed.stderr) if p)
        return completed.returncode, output[-6000:]
    except FileNotFoundError:
        return -1, f"Command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return -1, f"Timeout after {timeout}s"


def _git(args: list[str]) -> str:
    rc, out = _run(["git", *args], PROJECT_ROOT, timeout=15)
    return out.strip().split("\n")[0] if rc == 0 else "unknown"


def _file_sha256(path: Path) -> str:
    if not path.exists():
        return "unavailable"
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _tool_version(command: list[str]) -> str:
    rc, out = _run(command, PROJECT_ROOT, timeout=15)
    return out.strip().split("\n")[0] if rc == 0 else "unavailable"


def _collect_test_results() -> dict[str, Any]:
    results: dict[str, Any] = {}

    rc, out = _run(
        [PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider"], PROJECT_ROOT, timeout=300
    )
    results["backend"] = {
        "passed": rc == 0,
        "output_tail": out[-2000:],
    }

    rc, out = _run([NPM, "run", "test"], PROJECT_ROOT / "frontend", timeout=120)
    results["frontend"] = {
        "passed": rc == 0,
        "output_tail": out[-2000:],
    }

    return results


def _collect_evaluation() -> dict[str, Any]:
    rc, out = _run(
        [PYTHON, "-m", "app.evaluation.cli", "--dataset", "data/eval/golden_requirements_v1.json"],
        PROJECT_ROOT,
        timeout=120,
    )
    if rc != 0:
        return {"status": "unavailable", "output_tail": out[-1500:]}
    try:
        report_path = PROJECT_ROOT / "data" / "eval" / "results" / "evaluation-v1.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        return {
            "status": "completed",
            "dataset_version": report.get("dataset_version"),
            "evaluator_version": report.get("evaluator_version"),
            "total_cases": report.get("total_cases"),
            "passed_cases": report.get("passed_cases"),
            "threshold_status": report.get("threshold_status"),
            "metrics": {
                m.get("key", m.get("name", "unknown")): m.get("value")
                for m in report.get("metrics", [])
            },
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)}


def _docker_status() -> dict[str, Any]:
    rc, out = _run(["docker", "compose", "config", "--quiet"], PROJECT_ROOT, timeout=30)
    config_valid = rc == 0

    rc2, _ = _run(["docker", "info", "--format", "{{.ServerVersion}}"], PROJECT_ROOT, timeout=10)
    daemon_running = rc2 == 0

    return {
        "compose_config_valid": config_valid,
        "daemon_running": daemon_running,
        "images_built": "unavailable" if not daemon_running else "not_verified",
        "containers_started": "unavailable" if not daemon_running else "not_verified",
    }


def _migration_version() -> str:
    code = (
        "import sqlite3; c=sqlite3.connect('local-dev.db');"
        " print(c.execute('SELECT version_num FROM alembic_version')"
        ".fetchone()[0]); c.close()"
    )
    rc, out = _run([PYTHON, "-c", code], PROJECT_ROOT, timeout=10)
    return out.strip().split("\n")[-1] if rc == 0 else "unavailable"


def generate(output_dir: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "phase": "phase-1-baseline",
        "generated_at": datetime.now(UTC).isoformat(),
        "git": {
            "branch": _git(["rev-parse", "--abbrev-ref", "HEAD"]),
            "commit": _git(["rev-parse", "--short", "HEAD"]),
            "commit_full": _git(["rev-parse", "HEAD"]),
        },
        "environment": {
            "python_version": sys.version.split()[0],
            "node_version": _tool_version(["node", "--version"]),
            "operating_system": platform.platform(),
        },
        "provider": {
            "llm_provider": "fake",
            "llm_model": "fake-deterministic-v1",
            "embedding_provider": "fake",
            "embedding_model": "fake-hash-embedding-v1",
            "embedding_dimensions": 16,
            "reranker_provider": "none",
        },
        "data_hashes": {
            "golden_requirements_sha256": _file_sha256(
                PROJECT_ROOT / "data" / "eval" / "golden_requirements_v1.json"
            ),
            "retrieval_benchmark_sha256": _file_sha256(
                PROJECT_ROOT / "data" / "eval" / "retrieval_benchmark_v2.json"
            ),
            "department_scenarios_sha256": _file_sha256(
                PROJECT_ROOT / "data" / "eval" / "department_scenarios_v1.json"
            ),
            "policy_manifest_sha256": _file_sha256(
                PROJECT_ROOT / "data" / "public" / "policies" / "manifest.json"
            ),
            "phase8_sources_sha256": _file_sha256(
                PROJECT_ROOT / "data" / "public" / "policies" / "phase8_sources.json"
            ),
        },
        "database_migration_version": _migration_version(),
        "test_results": _collect_test_results(),
        "evaluation": _collect_evaluation(),
        "docker": _docker_status(),
        "notes": [
            "This is a phase-1 frozen baseline, not final competition results.",
            "All metrics use Fake providers and offline data; they do not"
            " represent real model performance.",
            "Retrieval benchmark metrics may be saturated (100%) on the current"
            " dataset and cannot prove semantic model gains.",
            "Docker image build and container start are marked unavailable when"
            " the daemon is not running.",
        ],
        "incomplete": [],
    }

    if not manifest["docker"]["daemon_running"]:
        manifest["incomplete"].append("docker_image_build")
        manifest["incomplete"].append("docker_container_start")
    if not manifest["test_results"]["backend"]["passed"]:
        manifest["incomplete"].append("backend_tests")
    if not manifest["test_results"]["frontend"]["passed"]:
        manifest["incomplete"].append("frontend_tests")

    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    report_path = output_dir / "report.md"
    report_path.write_text(_render_markdown(manifest), encoding="utf-8")

    return manifest


def _render_markdown(m: dict[str, Any]) -> str:
    lines = [
        "# Phase 1 Baseline Report",
        "",
        f"- Generated: {m['generated_at']}",
        f"- Git branch: `{m['git']['branch']}`",
        f"- Git commit: `{m['git']['commit']}`",
        f"- Python: {m['environment']['python_version']}",
        f"- Node: {m['environment']['node_version']}",
        f"- OS: {m['environment']['operating_system']}",
        "",
        "## Provider Configuration",
        "",
        "| Component | Provider | Model |",
        "|---|---|---|",
        f"| LLM | {m['provider']['llm_provider']} | {m['provider']['llm_model']} |",
        "| Embedding | "
        f"{m['provider']['embedding_provider']} | "
        f"{m['provider']['embedding_model']} "
        f"({m['provider']['embedding_dimensions']}d) |",
        f"| Reranker | {m['provider']['reranker_provider']} | — |",
        "",
        "## Data Hashes",
        "",
        "| File | SHA-256 |",
        "|---|---|",
    ]
    for name, sha in m["data_hashes"].items():
        lines.append(f"| {name} | `{sha}` |")
    lines += [
        "",
        f"## Database Migration: `{m['database_migration_version']}`",
        "",
        "## Test Results",
        "",
        f"- Backend: {'PASSED' if m['test_results']['backend']['passed'] else 'FAILED'}",
        f"- Frontend: {'PASSED' if m['test_results']['frontend']['passed'] else 'FAILED'}",
        "",
        "## Evaluation (Fake provider, offline)",
        "",
    ]
    ev = m["evaluation"]
    if ev.get("status") == "completed":
        lines += [
            "- Status: completed",
            f"- Dataset: {ev.get('dataset_version')}",
            f"- Evaluator: {ev.get('evaluator_version')}",
            f"- Cases: {ev.get('passed_cases')}/{ev.get('total_cases')} passed",
            f"- Threshold: {ev.get('threshold_status')}",
            "",
            "| Metric | Value |",
            "|---|---|",
        ]
        for key, val in ev.get("metrics", {}).items():
            lines.append(f"| {key} | {val} |")
    else:
        lines.append(f"- Status: {ev.get('status', 'unavailable')}")

    lines += [
        "",
        "## Docker",
        "",
        f"- Compose config valid: {m['docker']['compose_config_valid']}",
        f"- Daemon running: {m['docker']['daemon_running']}",
        f"- Images built: {m['docker']['images_built']}",
        f"- Containers started: {m['docker']['containers_started']}",
        "",
        "## Notes",
        "",
    ]
    for note in m["notes"]:
        lines.append(f"- {note}")
    if m["incomplete"]:
        lines += ["", "## Incomplete Items", ""]
        for item in m["incomplete"]:
            lines.append(f"- {item}")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "baseline",
    )
    args = parser.parse_args(argv)

    print(f"Generating baseline in {args.output_dir} ...")
    manifest = generate(args.output_dir)
    print(f"Manifest: {args.output_dir / 'manifest.json'}")
    print(f"Report:   {args.output_dir / 'report.md'}")
    print(f"Incomplete: {manifest['incomplete'] or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
