import { useEffect, useState } from 'react'

import { api } from '../lib/api'
import type { EvaluationMetric, EvaluationReport } from '../types/api'

function formatMetric(metric: EvaluationMetric): string {
  if (metric.value === null) return '不可用'
  if (metric.unit === 'ratio') return `${(metric.value * 100).toFixed(2)}%`
  if (metric.unit === 'milliseconds') return `${metric.value.toFixed(2)} ms`
  return `${metric.value.toFixed(2)} tokens`
}

export function EvaluationPage() {
  const [report, setReport] = useState<EvaluationReport | null>()

  useEffect(() => {
    let active = true
    api.getEvaluationSummary()
      .then((value) => {
        if (active) setReport(value)
      })
      .catch(() => {
        if (active) setReport(null)
      })
    return () => {
      active = false
    }
  }, [])

  const status = report?.readiness === 'ready' ? '门禁通过' : report ? '需要复核' : '未评测'
  const tone = report?.readiness === 'ready' ? 'success' : report ? 'warning' : 'neutral'

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">EVALUATION</p>
          <h1>评测结果</h1>
          <p>指标来自版本化黄金集和确定性批量评测，不展示手填或占位数字。</p>
        </div>
        <span className={`status status--${tone}`}>{report === undefined ? '加载中' : status}</span>
      </header>

      {report === undefined && <section className="empty-state"><p>正在读取评测报告…</p></section>}

      {report === null && (
        <section className="empty-state empty-state--evaluation">
          <span aria-hidden="true">∅</span>
          <h2>尚未取得评测报告</h2>
          <p>报告不存在或 API 暂不可用，因此不显示任何推测性指标。</p>
        </section>
      )}

      {report && (
        <>
          <section className="panel">
            <div className="panel__header"><h2>运行信息</h2></div>
            <dl className="summary-grid">
              <div><dt>黄金集</dt><dd>{report.dataset_version}</dd></div>
              <div><dt>评测器</dt><dd>{report.evaluator_version}</dd></div>
              <div><dt>案例</dt><dd>{report.passed_cases}/{report.total_cases} 逐案例通过</dd></div>
              <div><dt>运行 ID</dt><dd>{report.run_id}</dd></div>
            </dl>
          </section>

          <section className="panel">
            <div className="panel__header"><h2>实测指标</h2></div>
            <div className="metric-plan">
              {report.metrics.map((metric) => (
                <span key={metric.key}>
                  {metric.label}
                  <strong>{formatMetric(metric)}</strong>
                  <small>{metric.status}{metric.notes ? ` · ${metric.notes}` : ''}</small>
                </span>
              ))}
            </div>
          </section>

          <section className="panel">
            <div className="panel__header"><h2>适用限制</h2></div>
            <ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>
        </>
      )}
    </div>
  )
}
