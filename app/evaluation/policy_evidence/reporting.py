"""Report writers for the policy-evidence evaluation (JSON + Markdown)."""

from __future__ import annotations

from pathlib import Path

from .schemas import PolicyEvidenceEvaluationReport


def _markdown(report: PolicyEvidenceEvaluationReport) -> str:
    lines: list[str] = []
    lines.append("# Phase 4A 政策证据可信链路 · 评测报告")
    lines.append("")
    lines.append(f"- run_id: `{report.run_id}`")
    lines.append(f"- dataset: {report.dataset_split} / {report.dataset_version}")
    lines.append(f"- dataset_sha256: `{report.dataset_sha256}`")
    lines.append(f"- provider: `{report.provider}` · model: `{report.model}`")
    lines.append(f"- is_simulation: {report.is_simulation}")
    lines.append(f"- honesty_status: `{report.honesty_status}`")
    lines.append(f"- strategies: {', '.join(report.strategies)}")
    lines.append("")
    lines.append("> 诚实声明：默认 Fake 评测不调用真实模型，hybrid 策略为集成冒烟测试；")
    lines.append("> 真实模型政策泛化评测待授权后运行（honesty_status 已标记 pending）。")
    lines.append("")
    lines.append("## 指标")
    lines.append("")
    for name, metrics in report.metrics.items():
        if not metrics.model_dump(exclude_none=True):
            continue
        lines.append(f"### {name}")
        lines.append("")
        lines.append("| 指标 | 值 |")
        lines.append("|---|---|")
        flat: dict[str, float] = {}
        for group in (
            metrics.retrieval,
            metrics.applicability,
            metrics.evidence,
            metrics.hybrid,
            metrics.safety,
            metrics.efficiency,
        ):
            flat.update(group)
        for key, value in sorted(flat.items()):
            lines.append(f"| {key} | {value:.4f} |")
        lines.append("")
    if report.error_cases:
        lines.append("## 错误案例")
        lines.append("")
        for err in report.error_cases:
            lines.append(f"- `{err.strategy}` / `{err.case_id}` ({err.error_type}): {err.detail}")
        lines.append("")
    lines.append("## 案例结果")
    lines.append("")
    lines.append("| 策略 | 案例 | 类型 | 状态 | 命中 | V2 | 适用 | 审查节点 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in sorted(report.case_results, key=lambda x: (x.strategy, x.case_id)):
        lines.append(
            f"| {r.strategy} | {r.case_id} | {r.case_type} | {r.status or r.final_status or '-'} "
            f"| {r.hit_count} | {r.policy_evidence_count} | {r.has_applicable_evidence} "
            f"| {r.evidence_review_present} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_all_reports(report: PolicyEvidenceEvaluationReport, output_dir: Path) -> dict[str, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "evaluation_report.json"
    tmp = json_path.with_suffix(".json.tmp")
    tmp.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(json_path)
    md_path = output_dir / "evaluation_report.md"
    md_path.write_text(_markdown(report), encoding="utf-8")
    return {"json": json_path, "markdown": md_path}
