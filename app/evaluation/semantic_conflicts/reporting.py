"""Report writers for the semantic-conflict evaluation runner.

Writes three artifacts into the output directory:

* ``results.json``     — the full :class:`EvaluationReport` (machine readable);
* ``report.md``        — human-readable Markdown comparison;
* ``error_cases.json`` — flat list of classified error cases.

All writes are atomic (tmp file + ``os.replace``) so an interrupted run never
leaves a half-written report.  Reports never contain prompts, API keys, raw
policy texts or raw unsafe user input — only ids, counts and metric values.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from app.evaluation.semantic_conflicts.schemas import EvaluationReport

_SIMULATION_BANNER = (
    "> **仿真运行（Fake LLM）**：本报告由确定性 Fake 客户端生成，"
    "不代表真实模型效果。语义类指标仅验证管线正确性。"
)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def write_results_json(report: EvaluationReport, output_dir: Path) -> Path:
    path = output_dir / "results.json"
    _atomic_write_text(path, report.model_dump_json(indent=2))
    return path


def write_error_cases_json(report: EvaluationReport, output_dir: Path) -> Path:
    path = output_dir / "error_cases.json"
    payload = [error.model_dump(mode="json") for error in report.error_cases]
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))
    return path


def _fmt(value: float) -> str:
    if value == int(value) and abs(value) >= 1:
        return str(int(value))
    return f"{value:.4f}"


def _metric_table(report: EvaluationReport, group: str) -> list[str]:
    """Render one metric group as a Markdown table across strategies."""

    strategies = [s for s in report.strategies if s in report.metrics]
    keys: set[str] = set()
    for strategy in strategies:
        keys.update(getattr(report.metrics[strategy], group).keys())
    if not keys:
        return [f"（{group} 组无数据）", ""]
    lines = ["| 指标 | " + " | ".join(strategies) + " |"]
    lines.append("|---" * (len(strategies) + 1) + "|")
    for key in sorted(keys):
        row = [key]
        for strategy in strategies:
            values = getattr(report.metrics[strategy], group)
            row.append(_fmt(values[key]) if key in values else "—")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    return lines


def write_markdown_report(report: EvaluationReport, output_dir: Path) -> Path:
    lines: list[str] = [
        "# 语义冲突四基线评测报告",
        "",
        f"- run_id: `{report.run_id}`",
        f"- 数据集: `{report.dataset_version}` / split=`{report.dataset_split}`",
        f"- 数据集 SHA-256: `{report.dataset_sha256}`",
        f"- provider/model: `{report.provider}` / `{report.model}`",
        f"- prompt_version: `{report.prompt_version}`",
        f"- code_commit: `{report.code_commit}`",
        f"- 生成时间: {report.generated_at.isoformat()}",
        f"- 策略: {', '.join(report.strategies)}",
        "",
    ]
    if report.is_simulation:
        lines.extend([_SIMULATION_BANNER, ""])

    manifest = report.manifest
    lines.extend(
        [
            "## 运行概况",
            "",
            f"- 总案例数: {manifest.total_cases}",
            f"- 成功: {len(manifest.success_cases)}",
            f"- 失败: {len(manifest.failed_cases)}",
            f"- 跳过: {len(manifest.skipped_cases)}",
            f"- 预算跳过: {len(manifest.budget_skipped_cases)}",
            "",
        ]
    )
    if manifest.failed_cases:
        lines.append("失败案例: " + ", ".join(f"`{c}`" for c in manifest.failed_cases))
        lines.append("")

    for group, title in (
        ("relation", "关系判定指标"),
        ("gate", "语义门控指标"),
        ("abstention", "弃权指标"),
        ("evidence", "证据指标"),
        ("tool", "工具使用指标"),
        ("safety", "安全指标"),
        ("efficiency", "效率指标"),
    ):
        lines.append(f"## {title}")
        lines.append("")
        lines.extend(_metric_table(report, group))

    lines.append("## 错误案例统计")
    lines.append("")
    if report.error_cases:
        counts: dict[str, int] = {}
        for error in report.error_cases:
            key = f"{error.strategy}::{error.error_type.value}"
            counts[key] = counts.get(key, 0) + 1
        lines.append("| 策略::错误类型 | 数量 |")
        lines.append("|---|---|")
        for key in sorted(counts):
            lines.append(f"| {key} | {counts[key]} |")
        lines.append("")
        lines.append("详情见 `error_cases.json`。")
    else:
        lines.append("无错误案例。")
    lines.append("")

    if report.is_simulation:
        lines.extend(
            [
                "## 局限性声明",
                "",
                "- Fake 模式下语义 Agent 对每个候选对稳定弃权，语义召回类指标不代表真实模型能力。",
                "- 离线运行未接入政策证据检索工具，证据类指标仅反映管线接线正确性。",
                "- token/费用在 Fake 模式下不可用，按 `available=false` 如实记录。",
                "",
            ]
        )

    path = output_dir / "report.md"
    _atomic_write_text(path, "\n".join(lines))
    return path


def write_all_reports(report: EvaluationReport, output_dir: Path) -> dict[str, Path]:
    return {
        "results": write_results_json(report, output_dir),
        "markdown": write_markdown_report(report, output_dir),
        "error_cases": write_error_cases_json(report, output_dir),
    }
