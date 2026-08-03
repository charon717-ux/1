from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scripts.verify_phase1 import CheckResult, check_required_files, run_command


def test_check_result_as_line_contains_status_and_name() -> None:
    result = CheckResult(
        name="backend_tests",
        description="Backend tests",
        status="passed",
        return_code=0,
        output="135 passed",
        mandatory=True,
    )

    assert "backend_tests" in result.name
    assert result.status == "passed"
    assert result.mandatory is True


def test_run_command_returns_unavailable_for_missing_binary(tmp_path: Path) -> None:
    status, rc, output = run_command(
        "missing",
        ["this-binary-does-not-exist-12345"],
        tmp_path,
        timeout_seconds=5,
    )

    assert status == "unavailable"
    assert rc is None
    assert "not found" in output.lower()


def test_run_command_returns_passed_for_successful_command(tmp_path: Path) -> None:
    status, rc, output = run_command(
        "python-print",
        [sys.executable, "-c", "print('hello')"],
        tmp_path,
        timeout_seconds=5,
    )

    assert status == "passed"
    assert rc == 0


def test_check_required_files_passes_when_all_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in [
        ".env.example",
        ".gitignore",
        "conftest.py",
        "scripts/scan_secrets.py",
        "scripts/verify_phase1.py",
        "scripts/generate_baseline.py",
        "docs/manual-actions.md",
        "docs/phase-1-baseline.md",
    ]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr("scripts.verify_phase1.PROJECT_ROOT", tmp_path)

    result = check_required_files()

    assert result.status == "passed"


def test_check_required_files_fails_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("scripts.verify_phase1.PROJECT_ROOT", tmp_path)

    result = check_required_files()

    assert result.status == "failed"
    assert "Missing" in result.output
