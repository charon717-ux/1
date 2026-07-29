from __future__ import annotations

import json
from pathlib import Path

from app.schemas.evaluation import EvaluationReport


def write_json_report(report: EvaluationReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def read_json_report(path: Path) -> EvaluationReport:
    return EvaluationReport.model_validate_json(path.read_text(encoding="utf-8"))


def write_markdown_report(report: EvaluationReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown_report(report), encoding="utf-8")


def render_markdown_report(report: EvaluationReport) -> str:
    lines = [
        "# 真实评测报告",
        "",
        f"- 运行 ID：`{report.run_id}`",
        f"- 黄金集：`{report.dataset_version}`",
        f"- 评测器：`{report.evaluator_version}`",
        f"- 开始时间：`{report.started_at.isoformat()}`",
        f"- 完成时间：`{report.completed_at.isoformat()}`",
        f"- 案例：{report.total_cases}（逐案例通过 {report.passed_cases}，"
        f"未完全通过 {report.failed_cases}）",
        f"- {report.readiness_label}：`{report.readiness}`",
        "",
        "## 指标",
        "",
        "| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |",
        "|---|---:|---:|---|---|",
    ]
    for metric in report.metrics:
        if metric.value is None:
            value = "不可用"
        elif metric.unit == "ratio":
            value = f"{metric.value * 100:.2f}%"
        elif metric.unit == "milliseconds":
            value = f"{metric.value:.2f} ms"
        else:
            value = f"{metric.value:.2f} tokens"
        fraction = (
            "—"
            if metric.numerator is None or metric.denominator is None
            else f"{metric.numerator:.2f}/{metric.denominator:.2f}"
        )
        details = []
        if metric.threshold is not None:
            details.append(f"threshold={metric.threshold}")
        if metric.notes:
            details.append(metric.notes)
        note = "；".join(details) or "—"
        lines.append(f"| {metric.label} | {value} | {fraction} | {metric.status} | {note} |")

    lines.extend(
        [
            "",
            "## 逐案例结果",
            "",
            "| 案例 | 类型 | 通过 | 延迟 | 错误码 |",
            "|---|---|---|---:|---|",
        ]
    )
    for result in report.case_results:
        lines.append(
            f"| `{result.case_id}` | {result.kind} | "
            f"{'是' if result.passed else '否'} | {result.latency_ms:.2f} ms | "
            f"{result.error_code or '—'} |"
        )

    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report.limitations)
    lines.extend(
        [
            "",
            "本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。",
            "",
        ]
    )
    return "\n".join(lines)
