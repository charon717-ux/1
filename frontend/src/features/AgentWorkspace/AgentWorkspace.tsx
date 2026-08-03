import { useEffect } from 'react'

import { analyzeHybrid } from '../../api/hybridAnalysis'
import { apiMode } from '../../api/client'
import { ApiClientError } from '../../api/errors'
import { useAnalysisSessions } from '../../state/AnalysisSessionContext'
import { titleFromScenario } from '../../state/sessionFactory'
import type { AnalysisSession } from '../../state/sessionTypes'
import type { AnalysisRequestViewModel, AnalysisViewModel, FinalStatus } from '../../types/analysis'
import { AnalysisPanel } from './AnalysisPanel'
import { Composer, type ComposerInput } from './Composer'
import { ConversationThread, type ChatMessage } from './ConversationThread'
import { ConnectionBadge, EmptyState, ErrorState, LoadingState } from './shared'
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

function finalStatusToPageState(status: FinalStatus): PageState {
  return status
}

function buildResultMessages(analysis: AnalysisViewModel, timestamp: string): ChatMessage[] {
  const { finalStatus, relations, issues, coordinationSuggestions, errorCode } = analysis
  switch (finalStatus) {
    case 'completed':
      return [{ id: `a-${timestamp}`, kind: 'assistant', content: `分析完成：检出 ${relations.length} 项冲突关系、${issues.length} 项待澄清问题、${coordinationSuggestions.length} 条协调建议；政策证据已附可追溯定位。`, timestamp }]
    case 'waiting_for_human':
      return [{ id: `a-${timestamp}`, kind: 'assistant', content: '分析完成，但部分结论需要人工确认，请在右侧复核后再处理。', timestamp }]
    case 'needs_more_information':
      return [{ id: `a-${timestamp}`, kind: 'warning', content: '信息不足以判定部分冲突，已按诚实边界回避，未得出“未发现冲突”的结论；建议补充作业坐标与起降点后重新分析。', timestamp }]
    case 'manual_intervention_required':
      return [{ id: `a-${timestamp}`, kind: 'warning', content: '分析触发需要人工介入的条件，请交由专业人员处理。', timestamp }]
    case 'failed':
      return [{ id: `a-${timestamp}`, kind: 'error', content: errorCode ? `分析执行失败（${errorCode}）。` : '分析执行失败。', timestamp }]
  }
}

export function AgentWorkspace({
  requestedSessionId,
  onRouteChange,
}: {
  requestedSessionId?: string | null
  onRouteChange?: (sessionId: string, replace?: boolean) => void
}) {
  const {
    initialized,
    sessions,
    currentSession,
    currentSessionId,
    persistenceStatus,
    persistenceMessage,
    createSession,
    selectSession,
    appendMessages,
    startRun,
    markRunAnalyzing,
    completeRun,
    failRun,
    setActiveTab,
    renameSession,
  } = useAnalysisSessions()

  useEffect(() => {
    if (!initialized) return
    if (requestedSessionId) {
      if (sessions.some((candidate) => candidate.sessionId === requestedSessionId)) {
        if (requestedSessionId !== currentSessionId) selectSession(requestedSessionId)
        return
      }
      const created = createSession()
      onRouteChange?.(created.sessionId, true)
      return
    }
    if (currentSessionId) {
      onRouteChange?.(currentSessionId, true)
      return
    }
    const created = createSession()
    onRouteChange?.(created.sessionId, true)
  }, [initialized, requestedSessionId, sessions, currentSessionId, selectSession, createSession, onRouteChange])

  if (!initialized) return <LoadingState label="正在恢复本地分析会话…" />

  const session: AnalysisSession | null = requestedSessionId && requestedSessionId !== currentSessionId ? null : currentSession
  if (!session) return <LoadingState label="正在创建分析会话…" />

  const analysis = session.analysis
  const activeRun = session.runs.at(-1) ?? null
  const busy = activeRun?.status === 'submitting' || activeRun?.status === 'analyzing'
  const error = activeRun?.status === 'failed' ? activeRun.errorMessage : null
  const pageState: PageState = error
    ? 'error'
    : busy
      ? 'submitting'
      : !analysis
        ? 'idle'
        : finalStatusToPageState(analysis.finalStatus)

  const handleSubmit = async (input: ComposerInput) => {
    if (busy) return
    const sessionId = session.sessionId
    const requirementIds = input.requirementIds.length ? input.requirementIds : DEFAULT_IDS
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
    const runId = startRun(sessionId)
    if (!runId) return
    if (session.title === '新分析') renameSession(sessionId, titleFromScenario(input.scenario))
    appendMessages(sessionId, [
      { id: `u-${submittedAt}`, kind: 'user', content: input.scenario || `分析需求：${requirementIds.join('、')}`, timestamp: submittedAt },
      { id: `s-${submittedAt}`, kind: 'system_status', content: `已接收 ${requirementIds.length} 条需求，启动混合冲突分析工作流（确定性规则 + 语义模型${input.enablePolicy ? ' + 政策证据' : ''}）。`, timestamp: submittedAt },
    ], true)
    try {
      markRunAnalyzing(sessionId, runId)
      const result = await analyzeHybrid(request)
      completeRun(sessionId, runId, result, buildResultMessages(result, new Date().toISOString()))
    } catch (caught) {
      const message = caught instanceof ApiClientError ? caught.message : '分析请求失败，请稍后重试。'
      failRun(sessionId, runId, message, caught instanceof ApiClientError ? caught.code : undefined)
      appendMessages(sessionId, [{ id: `e-${new Date().toISOString()}`, kind: 'error', content: message, timestamp: new Date().toISOString() }], true)
    }
  }

  const renderRight = () => {
    switch (pageState) {
      case 'idle': return <EmptyState title="尚未开始分析" hint="在左侧描述需求场景并提交，右侧将展示结构化分析结果。" />
      case 'submitting': return <LoadingState label="正在执行混合冲突分析…" />
      case 'error': return <ErrorState title="分析请求失败" detail={error ?? undefined} />
      case 'failed': return <ErrorState title="分析执行失败" detail={analysis?.errorCode ?? activeRun?.errorCode ?? undefined} />
      default: return analysis ? <AnalysisPanel analysis={analysis} activeTab={session.ui.activeTab} onActiveTabChange={(tab) => setActiveTab(session.sessionId, tab)} /> : <EmptyState title="暂无结果" />
    }
  }

  return (
    <div className="page page--workspace">
      <header className="workspace-topbar">
        <div className="agent-profile">
          <span className="agent-profile__avatar" aria-hidden="true">低</span>
          <div><p className="eyebrow">HYBRID CONFLICT AGENT</p><h1>低空需求冲突分析</h1><span>确定性规则 + 语义模型 + 政策证据的混合工作流</span></div>
        </div>
        <div className="model-connection">
          <span aria-hidden="true" />{apiMode === 'mock' ? '演示环境' : '真实后端联调'} · <ConnectionBadge />
          <small className={`session-save-status session-save-status--${persistenceStatus}`}>{persistenceStatus === 'saved' ? '本地已保存' : persistenceStatus === 'saving' ? '正在本地保存' : persistenceStatus === 'unavailable' ? '本地存储不可用' : '本地保存失败'}</small>
        </div>
      </header>
      <p className="session-local-notice">会话仅保存在当前浏览器，不会自动同步到其他设备。</p>
      {persistenceMessage && <div className="session-persistence-warning" role="status">{persistenceMessage}</div>}
      {activeRun?.status === 'interrupted' && <div className="session-interrupted" role="status">{activeRun.errorMessage ?? '上一次分析在页面关闭或刷新时中断，无法自动恢复执行。可以重新提交该分析。'}</div>}
      <div className="ws-grid">
        <section className="ws-column ws-column--conversation" aria-label="Agent 对话主流程"><ConversationThread messages={session.messages} /><Composer onSubmit={handleSubmit} disabled={busy} /></section>
        <WorkflowStepList traces={analysis?.nodeTraces ?? []} finalStatus={analysis?.finalStatus ?? null} busy={busy} />
        <div className="ws-column ws-column--results">{renderRight()}</div>
      </div>
    </div>
  )
}
