from __future__ import annotations

from pathlib import Path

import pytest

from scripts.scan_secrets import Finding, mask, scan, scan_file


def test_mask_never_reveals_full_secret() -> None:
    assert mask("sk-6e91001df1bb4bc396c844d8283761f2") == "sk-6e9...61f2 (masked)"


def test_mask_short_value_fully_redacted() -> None:
    assert mask("abc") == "***"


def test_mask_allowlisted_fixture_labelled() -> None:
    result = mask("sk-abcdefghijklmnopqrstuvwx")
    assert "allowlisted fixture" in result


def test_scan_file_detects_high_risk_key(tmp_path: Path) -> None:
    target = tmp_path / "leak.txt"
    target.write_text("LARA_LLM_API_KEY=sk-6e91001df1bb4bc396c844d8283761f2\n", encoding="utf-8")

    findings = scan_file(target)

    assert findings
    assert any(f.risk == "high" for f in findings)


def test_scan_file_ignores_allowlisted_fixture(tmp_path: Path) -> None:
    target = tmp_path / "safe.txt"
    target.write_text("模拟密钥 sk-abcdefghijklmnopqrstuvwx 不可使用。\n", encoding="utf-8")

    findings = scan_file(target)

    assert not any(f.risk == "high" for f in findings)


def test_scan_skips_excluded_directories(tmp_path: Path) -> None:
    node_modules = tmp_path / "node_modules"
    node_modules.mkdir()
    leaked = node_modules / "config.json"
    leaked.write_text('{"key": "sk-6e91001df1bb4bc396c844d8283761f2"}', encoding="utf-8")

    findings = scan([tmp_path])

    assert not findings


def test_scan_returns_nonzero_exit_for_high_risk(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.scan_secrets import main

    target = tmp_path / "leak.py"
    target.write_text('key = "sk-6e91001df1bb4bc396c844d8283761f2"\n', encoding="utf-8")

    exit_code = main(["--paths", str(tmp_path)])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "sk-6e9" in captured.out
    assert "61f2" in captured.out
    # Full key must never appear in output.
    assert "sk-6e91001df1bb4bc396c844d8283761f2" not in captured.out
    assert "sk-6e91001df1bb4bc396c844d8283761f2" not in captured.err


def test_scan_returns_zero_when_clean(tmp_path: Path) -> None:
    from scripts.scan_secrets import main

    target = tmp_path / "clean.py"
    target.write_text('model = "fake-deterministic-v1"\n', encoding="utf-8")

    exit_code = main(["--paths", str(tmp_path)])

    assert exit_code == 0


def test_finding_as_line_contains_risk_and_path(tmp_path: Path) -> None:
    finding = Finding(
        path=str(tmp_path / "f.txt"),
        line_number=42,
        pattern_name="deepseek_api_key",
        risk="high",
        masked="sk-6e9...61f2 (masked)",
    )

    line = finding.as_line()

    assert "HIGH" in line
    assert "deepseek_api_key" in line
    assert ":42" in line
