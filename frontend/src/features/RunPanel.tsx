import { useState } from 'react'

import { StatusBadge } from '../components/StatusBadge'
import type { AgentWorkflowRun, PocDraft } from '../types/api'

type ResultTab = 'evidence' | 'matches' | 'poc' | 'trace'

const TAB_LABELS: Record<ResultTab, string> = {
  evidence: '证据与案例',
  matches: '能力匹配',
  poc: 'POC 预览',
  trace: 'Agent Trace',
}

function StringList({ items, empty = '暂无' }: { items: string[]; empty?: string }) {
  return items.length ? <ul className="compact-list">{items.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">{empty}</p>
}

function PocSection({ title, items }: { title: string; items: string[] }) {
  return <section><h3>{title}</h3><StringList items={items} /></section>
}

function PocPreview({ poc }: { poc: PocDraft }) {
  return (
    <div className="poc-grid">
      <section className="poc-grid__wide"><h3>场景与业务问题</h3><p>{poc.scenario_background}</p><p>{poc.business_problem}</p></section>
      <PocSection title="目标" items={poc.goals} />
      <PocSection title="非目标" items={poc.non_goals} />
      <PocSection title="所需能力" items={poc.required_capabilities} />
      <PocSection title="所需数据" items={poc.required_data} />
      <PocSection title="业务流程" items={poc.business_process} />
      <PocSection title="集成点" items={poc.integration_points} />
      <section className="poc-grid__wide"><h3>验证计划</h3><p>{poc.validation_plan}</p></section>
      <PocSection title="可观测指标" items={poc.observable_metrics} />
      <PocSection title="风险与依赖" items={poc.risks_and_dependencies} />
      <PocSection title="人工确认项" items={poc.human_confirmation_items} />
      <PocSection title="缺失信息" items={poc.missing_information} />
    </div>
  )
}

export function RunPanel({
  run,
  busy,
  onConfirm,
}: {
  run: AgentWorkflowRun
  busy: boolean
  onConfirm: (approved: boolean) => void
}) {
  const [tab, setTab] = useState<ResultTab>('matches')
  const evidence = run.poc_draft?.evidence_refs ?? []

  return (
    <section className="panel run-panel">
      <div className="panel__header">
        <div><p className="eyebrow">AGENT RUN</p><h2>多智能体分析结果</h2><small>run_id: {run.run_id}</small></div>
        <StatusBadge status={run.status} />
      </div>

      {run.error_code && <div className="error-banner" role="alert"><strong>工作流失败</strong><code>{run.error_code}</code></div>}
      {run.status === 'manual_intervention_required' && (
        <div className="notice notice--warning" role="alert">自动流程已停止，当前结果需要人工处理，系统不会继续循环。</div>
      )}

      <div className="result-tabs" role="tablist" aria-label="分析结果">
        {(Object.keys(TAB_LABELS) as ResultTab[]).map((item) => (
          <button key={item} type="button" role="tab" aria-selected={tab === item} className={tab === item ? 'active' : ''} onClick={() => setTab(item)}>{TAB_LABELS[item]}</button>
        ))}
      </div>

      <div className="tab-content" role="tabpanel">
        {tab === 'evidence' && (
          <div className="card-list">
            {evidence.length === 0 ? <div className="empty-inline">没有可用证据，相关结论必须退回或人工核验。</div> : evidence.map((item) => (
              <article key={`${item.document_id}-${item.chunk_id}`} className="evidence-card">
                <div><span>{item.jurisdiction_id}</span><h3>{item.title}</h3></div>
                <p>{item.quoted_summary}</p><small>支持：{item.supports_claim}</small>
              </article>
            ))}
          </div>
        )}
        {tab === 'matches' && (
          <div className="card-list">
            {run.capability_matches.map((match) => (
              <article key={match.capability_id} className="match-card">
                <div className="match-card__title"><div><h3>{match.provider_alias}</h3><small>辅助工程比较，不构成采购结论</small></div><strong>{Math.round(match.match_confidence * 100)}<small>/100</small></strong></div>
                <p>{match.explanation}</p>
                <div className="match-columns"><div><h4>覆盖</h4><StringList items={match.matched_fields} /></div><div><h4>缺口</h4><StringList items={match.uncovered_fields} empty="无" /></div><div><h4>冲突</h4><StringList items={match.conflicts} empty="无" /></div></div>
                {match.requires_manual_verification && <span className="manual-tag">需要人工核验</span>}
              </article>
            ))}
          </div>
        )}
        {tab === 'poc' && run.poc_draft && <PocPreview poc={run.poc_draft} />}
        {tab === 'trace' && (
          <ol className="trace-list">
            {run.steps.map((step) => (
              <li key={step.step_id}>
                <span className="trace-list__dot" aria-hidden="true" />
                <div><div className="trace-list__title"><h3>{step.step_name}</h3><StatusBadge status={step.status} /></div><p>{step.agent_name ?? 'deterministic_supervisor'}</p><small>{step.output_summary}</small><div className="tool-list">{step.tool_calls.map((tool) => <span key={tool.tool_name}>{tool.tool_name}</span>)}</div><footer>耗时 {step.latency_ms ?? 0} ms · 重试 {step.retry_count}</footer></div>
              </li>
            ))}
          </ol>
        )}
      </div>

      {run.status === 'waiting_for_human' && (
        <div className="human-gate">
          <div><strong>最终人工门禁</strong><p>请核对证据范围、能力缺口和 POC 假设后再确认。</p></div>
          <div><button type="button" className="button button--secondary" disabled={busy} onClick={() => onConfirm(false)}>退回人工处理</button><button type="button" className="button button--primary" disabled={busy} onClick={() => onConfirm(true)}>确认演示结果</button></div>
        </div>
      )}
    </section>
  )
}
