import { useState } from 'react'

import type { AgentAction, AgentCitation, AgentTurnEvent } from '../../api/agentChat'
import { apiMode } from '../../api/client'
import { downloadReport } from '../../lib/exportReport'
import type { AnalysisViewModel } from '../../types/analysis'
import {
  presentRequirementName,
  presentRequirementText,
  type RequirementLabelMap,
} from './requirementPresentation'

export type ChatMessageKind =
  | 'user'
  | 'assistant'
  | 'system_status'
  | 'tool_activity'
  | 'warning'
  | 'error'

export interface ChatMessage {
  id: string
  kind: ChatMessageKind
  content: string
  timestamp: string
  meta?: string
  events?: AgentTurnEvent[]
  citations?: AgentCitation[]
  action?: AgentAction
  analysisId?: string
  requirementLabels?: RequirementLabelMap
  jurisdictionId?: string | null
}

interface TaskStage {
  id: string
  label: string
  status: AgentTurnEvent['status']
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

function stageForEvent(event: AgentTurnEvent): Omit<TaskStage, 'status'> {
  if (event.kind === 'planning') return { id: 'planning', label: '任务理解' }
  if (event.kind === 'analysis') return { id: 'analysis', label: '结构化分析' }
  if (event.kind === 'answer') return { id: 'answer', label: '结果生成' }
  if (event.toolName === 'run_requirement_pipeline') return { id: 'requirement-pipeline', label: '需求工程分析' }
  if (event.toolName === 'search_policy_evidence') return { id: 'policy-search', label: '政策检索' }
  if (event.toolName === 'search_web') return { id: 'web-search', label: '公开资料检索' }
  return { id: `tool-${event.toolName ?? event.label}`, label: event.label }
}

function stageForAction(action: AgentAction): Omit<TaskStage, 'status'> {
  if (action === 'analyze' || action === 'reanalyze') return { id: 'requirement-pipeline', label: '需求工程分析' }
  if (action === 'search_policy') return { id: 'policy-search', label: '政策检索' }
  if (action === 'search_web') return { id: 'web-search', label: '公开资料检索' }
  return { id: 'answer', label: '结果生成' }
}

function taskStages(events: AgentTurnEvent[], action?: AgentAction): TaskStage[] {
  const stages = new Map<string, TaskStage>()
  for (const event of events) {
    const stage = stageForEvent(event)
    stages.set(stage.id, { ...stage, status: event.status })
  }
  if (stages.size === 0 && action) {
    const stage = stageForAction(action)
    stages.set(stage.id, { ...stage, status: 'completed' })
  }
  return [...stages.values()]
}

function SystemLine({ message }: { message: ChatMessage }) {
  const tone = message.kind === 'error' ? 'danger' : message.kind === 'warning' ? 'warning' : 'neutral'
  const icon = message.kind === 'error' ? '!' : message.kind === 'warning' ? '⚠' : '•'
  return (
    <div className={`workspace-system-line workspace-system-line--${tone}`} role={message.kind === 'error' ? 'alert' : undefined}>
      <span aria-hidden="true">{icon}</span>
      <div>{message.meta && <strong>{message.meta}</strong>}<p>{message.content}</p></div>
    </div>
  )
}

function TaskStageStrip({ events, action }: { events: AgentTurnEvent[]; action?: AgentAction }) {
  const stages = taskStages(events, action)
  if (stages.length === 0) return null
  return (
    <ol className="agent-stage-strip" aria-label="本轮任务阶段">
      {stages.map((stage) => (
        <li key={stage.id} className={`agent-stage agent-stage--${stage.status}`}>
          <span aria-hidden="true">{stage.status === 'completed' ? '✓' : stage.status === 'failed' ? '!' : stage.status === 'skipped' ? '–' : ''}</span>
          <div><strong>{stage.label}</strong><small>{stage.status === 'completed' ? '已完成' : stage.status === 'running' ? '进行中' : stage.status === 'failed' ? '未完成' : '已跳过'}</small></div>
        </li>
      ))}
    </ol>
  )
}

function ExecutionEventList({ events }: { events: AgentTurnEvent[] }) {
  if (events.length === 0) return null
  return (
    <section className="agent-event-log" aria-label="可审计执行事件">
      <header><strong>执行记录</strong><small>仅展示阶段与工具事件</small></header>
      <ol>
        {events.map((event, index) => (
          <li key={`${event.kind}-${event.label}-${index}`} className={`agent-event-row agent-event-row--${event.status}`}>
            <span aria-hidden="true">{event.status === 'completed' ? '✓' : event.status === 'failed' ? '!' : event.status === 'skipped' ? '–' : '●'}</span>
            <div><strong>{event.label}</strong>{event.detail && <p>{event.detail}</p>}</div>
            <small>{event.toolName ?? ''}</small>
          </li>
        ))}
      </ol>
    </section>
  )
}

function AgentCitations({ citations }: { citations: AgentCitation[] }) {
  if (citations.length === 0) return null
  return (
    <section className="agent-turn-citations" aria-label="本轮引用资料">
      <strong>本轮引用</strong>
      <ul>
        {citations.map((citation, index) => (
          <li key={`${citation.title}-${index}`}>
            <span>{citation.sourceKind === 'public_web' ? '公开网页' : '政策库'}</span>
            {citation.sourceUrl ? <a href={citation.sourceUrl} target="_blank" rel="noreferrer">{citation.title}</a> : <b>{citation.title}</b>}
          </li>
        ))}
      </ul>
    </section>
  )
}

function AgentResultSummary({ analysis, labels }: { analysis: AnalysisViewModel; labels: RequirementLabelMap }) {
  const [exportState, setExportState] = useState<'idle' | 'busy' | 'error'>('idle')
  const runExport = async (format: 'docx' | 'xlsx') => {
    if (exportState === 'busy') return
    setExportState('busy')
    try {
      await downloadReport(analysis, format)
      setExportState('idle')
    } catch {
      setExportState('error')
    }
  }
  const highRiskCount = analysis.relations.filter((relation) => relation.severity === 'high' || relation.severity === 'critical').length
  const visibleSuggestions = analysis.finalStatus === 'completed'
    && analysis.relations.length === 0
    && analysis.issues.length === 0
    ? analysis.coordinationSuggestions.filter((item) => !/(?:信息|证据).{0,4}不足|补充.{0,12}(?:信息|材料|依据)|待确认|待核验/.test(item.suggestedAction))
    : analysis.coordinationSuggestions
  const originalOrderIds = Object.keys(labels).filter((id) => analysis.requirementIds.includes(id))
  const displayRequirementIds = [
    ...originalOrderIds,
    ...analysis.requirementIds.filter((id) => !originalOrderIds.includes(id)),
  ]
  return (
    <section className="agent-result-summary" aria-label="结构化分析摘要">
      <div>
        <strong>A. 需求概述</strong>
        <dl><dt>需求数量</dt><dd>{analysis.requirementCount}</dd><dt>涉及需求</dt><dd>{displayRequirementIds.slice(0, 2).map((id) => presentRequirementName(id, labels)).join('、') || '—'}</dd></dl>
      </div>
      <div className="agent-result-summary__risk">
        <strong>B. 风险与冲突</strong>
        <dl><dt>冲突关系</dt><dd>{analysis.relations.length}</dd><dt>高风险项</dt><dd>{highRiskCount}</dd><dt>待核验</dt><dd>{analysis.issues.length}</dd></dl>
      </div>
      <div>
        <strong>C. 下一步建议</strong>
        {visibleSuggestions.length > 0
          ? <ul>{visibleSuggestions.slice(0, 3).map((item, index) => <li key={item.suggestionId ?? index}>{presentRequirementText(item.suggestedAction, labels)}</li>)}</ul>
          : <p>本次未生成新的协调建议。</p>}
      </div>
      {apiMode === 'real' && (
        <footer>
          <span>导出结构化结果</span>
          <button type="button" onClick={() => void runExport('docx')} disabled={exportState === 'busy'}>Word</button>
          <button type="button" onClick={() => void runExport('xlsx')} disabled={exportState === 'busy'}>Excel</button>
          {exportState === 'error' && <small role="status">导出失败，请重试</small>}
        </footer>
      )}
    </section>
  )
}

function AgentTaskCard({ message, analysis }: { message: ChatMessage; analysis: AnalysisViewModel | null }) {
  const events = message.events ?? []
  const turnAnalysis = message.analysisId && analysis?.analysisId === message.analysisId ? analysis : null
  const answerParagraphs = presentRequirementText(
    message.content,
    message.requirementLabels ?? {},
  ).split(/\n{2,}/).filter(Boolean)
  return (
    <article className="agent-task-card">
      <header className="agent-task-card__header">
        <div><span className="agent-task-card__mark" aria-hidden="true">低</span><strong>低空智策 Agent</strong></div>
        <time dateTime={message.timestamp}>{formatTime(message.timestamp)}</time>
      </header>
      <TaskStageStrip events={events} action={message.action} />
      <ExecutionEventList events={events} />
      {turnAnalysis && <AgentResultSummary analysis={turnAnalysis} labels={message.requirementLabels ?? {}} />}
      <section className="agent-generated-answer" aria-label="Agent 自然语言回答">
        <strong>分析答复</strong>
        {answerParagraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
      </section>
      <AgentCitations citations={message.citations ?? []} />
    </article>
  )
}

export function ConversationThread({
  messages,
  liveEvents = [],
  analysis = null,
}: {
  messages: ChatMessage[]
  liveEvents?: AgentTurnEvent[]
  analysis?: AnalysisViewModel | null
}) {
  return (
    <div className="workspace-conversation" aria-label="Agent 对话" aria-live="polite">
      <div className="workspace-conversation__feed">
        {messages.length === 0 && (
          <div className="workspace-conversation__empty">
            <strong>请描述需要协同分析的低空任务</strong>
            <p>可直接提出任务目标、涉及区域、参与部门或希望核验的政策问题。</p>
          </div>
        )}
        {messages.map((message) => {
          if (message.kind === 'user') {
            return (
              <article key={message.id} className="user-request-row">
                <strong>你</strong><p>{message.content}</p><time dateTime={message.timestamp}>{formatTime(message.timestamp)}</time>
              </article>
            )
          }
          if (message.kind === 'assistant') return <AgentTaskCard key={message.id} message={message} analysis={analysis} />
          return <SystemLine key={message.id} message={message} />
        })}
        {liveEvents.length > 0 && (
          <article className="agent-task-card agent-task-card--live" aria-label="Agent 正在执行">
            <header className="agent-task-card__header"><div><span className="agent-task-card__mark" aria-hidden="true">低</span><strong>低空智策 Agent</strong></div><span>正在执行</span></header>
            <TaskStageStrip events={liveEvents} />
            <ExecutionEventList events={liveEvents} />
            <p className="agent-task-card__working">正在基于当前任务推进受控分析…</p>
          </article>
        )}
      </div>
    </div>
  )
}
