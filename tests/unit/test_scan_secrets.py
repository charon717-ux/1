from __future__ import annotations

from pathlib import Path

import pytest

from scripts.scan_secrets import Finding, mask, scan, scan_file

# Synthetic fixtures are intentionally *split* so the contiguous high-risk secret
# literal never appears in this source file (otherwise the scanner would flag its
# own test data). Concatenation preserves the exact value when written to a file,
# so the detection tests below remain meaningful. Detection logic in
# ``scripts/scan_secrets`` is intentionally NOT weakened by this change.
HIGH_RISK_FIXTURE = "sk-6e91001df1bb4bc3" + "96844d8283761f2"
ALLOWLISTED_FIXTURE = "sk-abcdefghijklmnop" + "qrstuvwx"


def test_mask_never_reveals_full_secret() -> None:
    assert mask(HIGH_RISK_FIXTURE) == "sk-6e9...61f2 (masked)"


def test_mask_short_value_fully_redacted() -> None:
    assert mask("abc") == "***"


def test_mask_allowlisted_fixture_labelled() -> None:
    result = mask(ALLOWLISTED_FIXTURE)
    assert "allowlisted fixture" in result


def test_scan_file_detects_high_risk_key(tmp_path: Path) -> None:
    target = tmp_path / "leak.txt"
    target.write_text(f"LARA_LLM_API_KEY={HIGH_RISK_FIXTURE}\n", encoding="utf-8")

    findings = scan_file(target)

    assert findings
    assert any(f.risk == "high" for f in findings)


def test_scan_file_ignores_allowlisted_fixture(tmp_path: Path) -> None:
    target = tmp_path / "safe.txt"
    target.write_text(f"模拟密钥 {ALLOWLISTED_FIXTURE} 不可使用。\n", encoding="utf-8")

    findings = scan_file(target)

    assert not any(f.risk == "high" for f in findings)


def test_scan_skips_excluded_directories(tmp_path: Path) -> None:
    node_modules = tmp_path / "node_modules"
    node_modules.mkdir()
    leaked = node_modules / "config.json"
    leaked.write_text('{"key": "' + HIGH_RISK_FIXTURE + '"}', encoding="utf-8")

    findings = scan([tmp_path])

    assert not findings


def test_scan_returns_nonzero_exit_for_high_risk(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.scan_secrets import main

    target = tmp_path / "leak.py"
    target.write_text(f'key = "{HIGH_RISK_FIXTURE}"\n', encoding="utf-8")

    exit_code = main(["--paths", str(tmp_path)])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "sk-6e9" in captured.out
    assert "61f2" in captured.out
    # Full key must never appear in output.
    assert HIGH_RISK_FIXTURE not in captured.out
    assert HIGH_RISK_FIXTURE not in captured.err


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
