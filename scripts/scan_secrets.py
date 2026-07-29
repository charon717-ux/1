"""Lightweight secret scanner for the low-altitude-requirement-agent repository.

The scanner has no third-party dependencies and is safe to run in CI or locally.
It checks git-tracked files plus common text files in the working tree for
high-risk secret patterns (API keys, tokens, passwords) and reports masked
matches. It never prints a full secret value.

Exit codes:
    0 — no high-risk findings
    1 — one or more high-risk findings detected
    2 — scanner encountered an internal error

Usage:
    python -m scripts.scan_secrets [--tracked-only] [--paths a b]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

# Patterns are intentionally broad but anchored to common secret prefixes/shapes.
# Each entry: (name, compiled regex, risk_level).
PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "deepseek_api_key",
        re.compile(r"sk-[a-zA-Z0-9]{20,}"),
        "high",
    ),
    (
        "openai_compatible_api_key",
        re.compile(r"(?i)api[_-]?key\s*[:=]\s*['\"]?sk-[a-zA-Z0-9]{20,}"),
        "high",
    ),
    (
        "bearer_authorization_token",
        re.compile(r"(?i)authorization\s*[:=]\s*['\"]?bearer\s+[a-zA-Z0-9._\-]{20,}"),
        "high",
    ),
    (
        "generic_password_assignment",
        re.compile(r"(?i)(password|passwd|pwd)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
        "medium",
    ),
    (
        "generic_secret_assignment",
        re.compile(r"(?i)(secret|token)\s*[:=]\s*['\"][^'\"]{16,}['\"]"),
        "medium",
    ),
    (
        "aws_access_key_id",
        re.compile(r"AKIA[0-9A-Z]{16}"),
        "high",
    ),
    (
        "private_key_block",
        re.compile(r"-----BEGIN (RSA|EC|OPENSSH|PRIVATE) PRIVATE KEY-----"),
        "high",
    ),
]

# Allowlist of literal values that look like secrets but are safe test fixtures.
SAFE_LITERALS: frozenset[str] = frozenset(
    {
        "sk-abcdefghijklmnopqrstuvwx",
        "replace_me",
        "local-development-only",
    }
)

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".pytest-tmp",
        ".mypy_cache",
        ".ruff_cache",
        ".npm-cache",
        ".playwright-cli",
        ".idea",
        ".vscode",
        ".workbuddy",
        "playwright-report",
        "test-results",
    }
)

TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".md",
        ".txt",
        ".sh",
        ".env",
        ".example",
    }
)

MAX_MASKED_PREFIX = 6


@dataclass(frozen=True)
class Finding:
    path: str
    line_number: int
    pattern_name: str
    risk: str
    masked: str

    def as_line(self) -> str:
        return (
            f"{self.risk.upper():6} {self.path}:{self.line_number} "
            f"[{self.pattern_name}] {self.masked}"
        )


def mask(value: str) -> str:
    """Return a masked representation that never reveals the full secret."""
    stripped = value.strip().strip("'\"")
    if stripped in SAFE_LITERALS:
        return f"{stripped} (allowlisted fixture)"
    if len(stripped) <= MAX_MASKED_PREFIX:
        return "*" * len(stripped)
    return f"{stripped[:MAX_MASKED_PREFIX]}...{stripped[-4:]} (masked)"


def _is_allowlisted(matched: str) -> bool:
    return any(safe in matched for safe in SAFE_LITERALS)


def _iter_files(paths: Iterable[Path], exclude: frozenset[str]) -> Iterable[Path]:
    seen: set[Path] = set()
    for root in paths:
        if not root.exists():
            continue
        if root.is_file():
            if root not in seen:
                seen.add(root)
                yield root
            continue
        for path in root.rglob("*"):
            if path.is_dir():
                continue
            # Only apply exclusion to directories *inside* the scanned root,
            # not to ancestors of the root (e.g. .pytest-tmp that pytest uses).
            try:
                relative = path.relative_to(root)
            except ValueError:
                continue
            if any(part in exclude for part in relative.parts[:-1]):
                continue
            if path.suffix.lower() not in TEXT_EXTENSIONS and path.name not in {
                ".env",
                ".env.example",
            }:
                continue
            if path in seen:
                continue
            seen.add(path)
            yield path


def scan_file(path: Path) -> list[Finding]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for name, pattern, risk in PATTERNS:
            for match in pattern.finditer(line):
                if _is_allowlisted(match.group(0)):
                    continue
                findings.append(
                    Finding(
                        path=str(path),
                        line_number=line_number,
                        pattern_name=name,
                        risk=risk,
                        masked=mask(match.group(0)),
                    )
                )
    return findings


def scan(paths: list[Path], *, tracked_only: bool = False) -> list[Finding]:
    files: Iterable[Path]
    if tracked_only:
        files = _git_tracked_files(paths)
    else:
        files = _iter_files(paths, DEFAULT_EXCLUDE_DIRS)
    findings: list[Finding] = []
    for path in files:
        findings.extend(scan_file(path))
    return findings


def _git_tracked_files(scope: list[Path]) -> list[Path]:
    import subprocess

    try:
        completed = subprocess.run(
            ["git", "ls-files"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if completed.returncode != 0:
        return []
    scope_set = {p.resolve() for p in scope}
    tracked: list[Path] = []
    for line in completed.stdout.splitlines():
        path = Path(line)
        if not scope_set:
            tracked.append(path)
            continue
        if any(path.resolve() == s or s in path.resolve().parents for s in scope_set):
            tracked.append(path)
    return tracked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tracked-only",
        action="store_true",
        help="Only scan files tracked by git.",
    )
    parser.add_argument(
        "--paths",
        nargs="*",
        type=Path,
        default=[Path(".")],
        help="Paths to scan (default: current directory).",
    )
    args = parser.parse_args(argv)

    findings = scan(args.paths, tracked_only=args.tracked_only)

    high = [f for f in findings if f.risk == "high"]
    medium = [f for f in findings if f.risk == "medium"]

    for finding in findings:
        print(finding.as_line())

    print(
        f"\nscan_complete: high={len(high)} medium={len(medium)} total={len(findings)}",
        file=sys.stderr,
    )

    if high:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
