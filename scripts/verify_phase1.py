"""Phase 1 baseline acceptance script.

Runs a unified set of checks to verify the engineering baseline is frozen:
git cleanliness, secret scanning, backend tests/lint/types, frontend tests/build,
and Docker Compose configuration validation. Never calls paid APIs.

Exit codes:
    0 — all mandatory checks passed
    1 — one or more mandatory checks failed

Usage:
    python -m scripts.verify_phase1 [--skip-docker] [--skip-e2e] [--output PATH]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CHECKS: list[dict[str, Any]] = [
    {
        "name": "git_clean",
        "description": "Git working tree has no untracked or modified files after baseline commit",
        "command": ["git", "status", "--porcelain"],
        "cwd": PROJECT_ROOT,
        "mandatory": True,
        "expect_empty_output": True,
    },
    {
        "name": "secret_scan",
        "description": "No high-risk secrets in tracked files",
        "command": [
            str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "scripts.scan_secrets",
            "--tracked-only",
        ],
        "cwd": PROJECT_ROOT,
        "mandatory": True,
    },
    {
        "name": "backend_tests",
        "description": "Backend pytest suite passes",
        "command": [
            str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        "cwd": PROJECT_ROOT,
        "timeout": 300,
        "mandatory": True,
    },
    {
        "name": "backend_ruff",
        "description": "Ruff lint passes",
        "command": [
            str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "ruff",
            "check",
            ".",
        ],
        "cwd": PROJECT_ROOT,
        "mandatory": True,
    },
    {
        "name": "backend_ruff_format",
        "description": "Ruff format check passes",
        "command": [
            str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "ruff",
            "format",
            "--check",
            ".",
        ],
        "cwd": PROJECT_ROOT,
        "mandatory": True,
    },
    {
        "name": "backend_mypy",
        "description": "mypy type check passes",
        "command": [
            str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "mypy",
            "app",
            "scripts",
            "conftest.py",
        ],
        "cwd": PROJECT_ROOT,
        "timeout": 180,
        "mandatory": True,
    },
    {
        "name": "frontend_lint",
        "description": "Frontend ESLint passes",
        "command": ["npm.cmd", "run", "lint"],
        "cwd": PROJECT_ROOT / "frontend",
        "timeout": 120,
        "mandatory": True,
    },
    {
        "name": "frontend_test",
        "description": "Frontend Vitest passes",
        "command": ["npm.cmd", "run", "test"],
        "cwd": PROJECT_ROOT / "frontend",
        "timeout": 120,
        "mandatory": True,
    },
    {
        "name": "frontend_build",
        "description": "Frontend production build succeeds",
        "command": ["npm.cmd", "run", "build"],
        "cwd": PROJECT_ROOT / "frontend",
        "timeout": 180,
        "mandatory": True,
    },
    {
        "name": "docker_compose_config",
        "description": "Docker Compose configuration is valid",
        "command": ["docker", "compose", "config", "--quiet"],
        "cwd": PROJECT_ROOT,
        "timeout": 30,
        "mandatory": False,
        "skip_flag": "skip_docker",
    },
]

E2E_CHECK: dict[str, Any] = {
    "name": "frontend_e2e",
    "description": "Playwright E2E tests pass",
    "command": ["npm.cmd", "run", "test:e2e"],
    "cwd": PROJECT_ROOT / "frontend",
    "timeout": 300,
    "mandatory": False,
    "skip_flag": "skip_e2e",
}

REQUIRED_FILES: list[str] = [
    ".env.example",
    ".gitignore",
    "conftest.py",
    "scripts/scan_secrets.py",
    "scripts/verify_phase1.py",
    "scripts/generate_baseline.py",
    "docs/manual-actions.md",
    "docs/phase-1-baseline.md",
]


@dataclass(frozen=True)
class CheckResult:
    name: str
    description: str
    status: str
    return_code: int | None
    output: str
    mandatory: bool


@dataclass
class VerificationReport:
    generated_at: str
    git_branch: str
    git_commit: str
    python_version: str
    node_version: str
    operating_system: str
    results: list[CheckResult] = field(default_factory=list)

    @property
    def all_mandatory_passed(self) -> bool:
        return all(r.status == "passed" for r in self.results if r.mandatory)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "git_branch": self.git_branch,
            "git_commit": self.git_commit,
            "python_version": self.python_version,
            "node_version": self.node_version,
            "operating_system": self.operating_system,
            "all_mandatory_passed": self.all_mandatory_passed,
            "results": [asdict(r) for r in self.results],
        }


def run_command(
    name: str,
    command: list[str],
    cwd: Path,
    timeout_seconds: int = 300,
) -> tuple[str, int | None, str]:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError:
        return "unavailable", None, f"Command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return "failed", None, f"Timeout after {timeout_seconds}s"

    status = "passed" if completed.returncode == 0 else "failed"
    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    return status, completed.returncode, output[-8000:]


def _git_info() -> tuple[str, str]:
    def _run(args: list[str]) -> str:
        try:
            completed = subprocess.run(
                ["git", *args],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            return completed.stdout.strip() if completed.returncode == 0 else "unknown"
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return "unknown"

    return _run(["rev-parse", "--abbrev-ref", "HEAD"]), _run(["rev-parse", "--short", "HEAD"])


def _tool_version(command: list[str]) -> str:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        return (
            completed.stdout.strip().split("\n")[0] if completed.returncode == 0 else "unavailable"
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "unavailable"


def check_required_files() -> CheckResult:
    missing = [f for f in REQUIRED_FILES if not (PROJECT_ROOT / f).exists()]
    if missing:
        return CheckResult(
            name="required_files",
            description="All required phase-1 files exist",
            status="failed",
            return_code=1,
            output=f"Missing: {', '.join(missing)}",
            mandatory=True,
        )
    return CheckResult(
        name="required_files",
        description="All required phase-1 files exist",
        status="passed",
        return_code=0,
        output="All required files present",
        mandatory=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-docker", action="store_true", help="Skip Docker-related checks")
    parser.add_argument("--skip-e2e", action="store_true", help="Skip Playwright E2E tests")
    parser.add_argument("--output", type=Path, default=None, help="Write JSON report to this path")
    args = parser.parse_args(argv)

    import platform

    branch, commit = _git_info()
    report = VerificationReport(
        generated_at=datetime.now(UTC).isoformat(),
        git_branch=branch,
        git_commit=commit,
        python_version=sys.version.split()[0],
        node_version=_tool_version(["node", "--version"]),
        operating_system=platform.platform(),
    )

    report.results.append(check_required_files())

    for check in CHECKS:
        skip_flag = check.get("skip_flag")
        if skip_flag == "skip_docker" and args.skip_docker:
            report.results.append(
                CheckResult(
                    name=check["name"],
                    description=check["description"],
                    status="skipped",
                    return_code=None,
                    output="Skipped via --skip-docker",
                    mandatory=check["mandatory"],
                )
            )
            continue

        expect_empty = check.get("expect_empty_output", False)
        status, rc, output = run_command(
            check["name"],
            check["command"],
            Path(check["cwd"]),
            timeout_seconds=check.get("timeout", 300),
        )
        if expect_empty and status == "passed" and output.strip():
            status = "failed"
            rc = 1
            output = f"Expected empty output but got:\n{output[:2000]}"

        report.results.append(
            CheckResult(
                name=check["name"],
                description=check["description"],
                status=status,
                return_code=rc,
                output=output,
                mandatory=check["mandatory"],
            )
        )

    if not args.skip_e2e:
        status, rc, output = run_command(
            E2E_CHECK["name"],
            E2E_CHECK["command"],
            Path(E2E_CHECK["cwd"]),
            timeout_seconds=E2E_CHECK["timeout"],
        )
        report.results.append(
            CheckResult(
                name=E2E_CHECK["name"],
                description=E2E_CHECK["description"],
                status=status,
                return_code=rc,
                output=output,
                mandatory=E2E_CHECK["mandatory"],
            )
        )
    else:
        report.results.append(
            CheckResult(
                name="frontend_e2e",
                description=E2E_CHECK["description"],
                status="skipped",
                return_code=None,
                output="Skipped via --skip-e2e",
                mandatory=False,
            )
        )

    report_dict = report.to_dict()
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(
            json.dumps(report_dict, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    print(f"\nPhase 1 Verification — {report.generated_at}")
    print(f"Branch: {report.git_branch}  Commit: {report.git_commit}")
    print(f"Python: {report.python_version}  Node: {report.node_version}")
    print(f"OS: {report.operating_system}\n")
    print(f"{'Check':<28} {'Status':<12} {'Mandatory':<10} {'RC'}")
    print("-" * 62)
    for r in report.results:
        print(f"{r.name:<28} {r.status:<12} {'yes' if r.mandatory else 'no':<10} {r.return_code}")
    print("-" * 62)

    if report.all_mandatory_passed:
        print("\nResult: ALL MANDATORY CHECKS PASSED")
        return 0
    failed = [r for r in report.results if r.mandatory and r.status != "passed"]
    print(f"\nResult: {len(failed)} mandatory check(s) failed: {', '.join(r.name for r in failed)}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
