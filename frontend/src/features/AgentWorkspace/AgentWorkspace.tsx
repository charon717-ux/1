import { useState } from 'react'

import { analyzeHybrid } from '../../api/hybridAnalysis'
import { ApiClientError } from '../../api/errors'
import type {
  AnalysisRequestViewModel,
  AnalysisViewModel,
  FinalStatus,
} from '../../types/analysis'
import { AnalysisPanel } from './AnalysisPanel'
import { Composer, type ComposerInput } from './Composer'
import { ConversationThread, type ChatMessage } from './ConversationThread'
import { EmptyState, ErrorState, LoadingState, ConnectionBadge } from './shared'
import { apiMode } from '../../api/client'
import { WorkflowStepList } from './WorkflowStepList'

type PageState =
  | 'idle'
  | 'submitting'
  | 'error'
  | 'completed'
  | 'waiting_for_human'
  | 'needs_more_information'
  | 'manual_intervention_required'
  | 'failed'

const DEFAULT_IDS = ['REQ-2026-001', 'REQ-2026-002']

const WELCOME: ChatMessage = {
  id: 'welcome',
  kind: 'assistant',
  content:
    '你好，我是低空需求分析助手。请描述需要核查的无人机需求场景（建议至少两项需求），系统将执行确定性规则与语义模型的混合冲突分析，并附可追溯的政策证据。',
  timestamp: new Date().toISOString(),
}

function finalStatusToPageState(status: FinalStatus): PageState {
  switch (status) {
    case 'completed':
      return 'completed'
    case 'waiting_for_human':
      return 'waiting_for_human'
    case 'needs_more_information':
      return 'needs_more_information'
    case 'manual_intervention_required':
      return 'manual_intervention_required'
    case 'failed':
      return 'failed'
  }
}

function buildResultMessages(analysis: AnalysisViewModel, timestamp: string): ChatMessage[] {
  const { finalStatus, relations, issues, coordinationSuggestions, errorCode } = analysis
  switch (finalStatus) {
    case 'completed':
      return [
        {
          id: `a-${timestamp}`,
          kind: 'assistant',
          content: `分析完成：检出 ${relations.length} 项冲突关系、${issues.length} 项待澄清问题、${coordinationSuggestions.length} 条协调建议；政策证据已附可追溯定位。`,
          timestamp,
        },
      ]
    case 'waiting_for_human':
      return [
        {
          id: `a-${timestamp}`,
          kind: 'assistant',
          content: '分析完成，但部分结论需要人工确认，请在右侧复核后再处理。',
          timestamp,
        },
      ]
    case 'needs_more_information':
      return [
        {
          id: `a-${timestamp}`,
          kind: 'warning',
          content:
            '信息不足以判定部分冲突，已按诚实边界回避，未得出“未发现冲突”的结论；建议补充作业坐标与起降点后重新分析。',
          timestamp,
        },
      ]
    case 'manual_intervention_required':
      return [
        {
          id: `a-${timestamp}`,
          kind: 'warning',
          content: '分析触发需要人工介入的条件，请交由专业人员处理。',
          timestamp,
        },
      ]
    case 'failed':
      return [
        {
          id: `a-${timestamp}`,
          kind: 'error',
          content: errorCode ? `分析执行失败（${errorCode}）。` : '分析执行失败。',
          timestamp,
        },
      ]
  }
}

export function AgentWorkspace() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME])
  const [analysis, setAnalysis] = useState<AnalysisViewModel | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const pageState: PageState = error
    ? 'error'
    : busy
      ? 'submitting'
      : !analysis
        ? 'idle'
        : finalStatusToPageState(analysis.finalStatus)

  const handleSubmit = async (input: ComposerInput) => {
    if (busy) return
    const requirementIds = input.requirementIds.length ? input.requirementIds : DEFAULT_IDS
    // Budgets are sent as `null` so the backend applies its own (server-capped)
    // defaults. Sending explicit values risks a 422 if they exceed the caps.
    const request: AnalysisRequestViewModel = {
      requirementIds,
      enableSemanticAnalysis: input.enableSemantic,
      enablePolicyEvidence: input.enablePolicy,
      requireHumanConfirmation: input.requireHuman,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: true,
    }
    const submittedAt = new Date().toISOString()
    setBusy(true)
    setError(null)
    setAnalysis(null)
    setMessages((prev) => [
      ...prev,
      {
        id: `u-${submittedAt}`,
        kind: 'user',
        content: input.scenario || `分析需求：${requirementIds.join('、')}`,
        timestamp: submittedAt,
      },
      {
        id: `s-${submittedAt}`,
        kind: 'system_status',
        content: `已接收 ${requirementIds.length} 条需求，启动混合冲突分析工作流（确定性规则 + 语义模型${input.enablePolicy ? ' + 政策证据' : ''}）。`,
        timestamp: submittedAt,
      },
    ])
    try {
      const result = await analyzeHybrid(request)
      const finishedAt = new Date().toISOString()
      setAnalysis(result)
      setMessages((prev) => [...prev, ...buildResultMessages(result, finishedAt)])
    } catch (err) {
      const message = err instanceof ApiClientError ? err.message : '分析请求失败，请稍后重试。'
      setError(message)
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${new Date().toISOString()}`,
          kind: 'error',
          content: message,
          timestamp: new Date().toISOString(),
        },
      ])
    } finally {
      setBusy(false)
    }
  }

  const renderRight = () => {
    switch (pageState) {
      case 'idle':
        return <EmptyState title="尚未开始分析" hint="在左侧描述需求场景并提交，右侧将展示结构化分析结果。" />
      case 'submitting':
        return <LoadingState label="正在执行混合冲突分析…" />
      case 'error':
        return <ErrorState title="分析请求失败" detail={error ?? undefined} />
      case 'failed':
        return <ErrorState title="分析执行失败" detail={analysis?.errorCode ?? undefined} />
      default:
        return analysis ? <AnalysisPanel analysis={analysis} /> : <EmptyState title="暂无结果" />
    }
  }

  return (
    <div className="page page--workspace">
      <header className="workspace-topbar">
        <div className="agent-profile">
          <span className="agent-profile__avatar" aria-hidden="true">低</span>
          <div>
            <p className="eyebrow">HYBRID CONFLICT AGENT</p>
            <h1>低空需求冲突分析</h1>
            <span>确定性规则 + 语义模型 + 政策证据的混合工作流</span>
          </div>
        </div>
        <div className="model-connection">
          <span aria-hidden="true" />
          {apiMode === 'mock' ? '演示环境' : '真实后端联调'} · <ConnectionBadge />
        </div>
      </header>

      <div className="ws-grid">
        <section className="ws-column ws-column--conversation" aria-label="Agent 对话主流程">
          <ConversationThread messages={messages} />
          <Composer onSubmit={handleSubmit} disabled={busy} />
        </section>

        <WorkflowStepList
          traces={analysis?.nodeTraces ?? []}
          finalStatus={analysis?.finalStatus ?? null}
          busy={busy}
        />

        <div className="ws-column ws-column--results">{renderRight()}</div>
      </div>
    </div>
  )
}
