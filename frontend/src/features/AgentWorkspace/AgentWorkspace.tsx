import { useEffect, useState } from 'react'

import { analyzeHybrid } from '../../api/hybridAnalysis'
import { sendAgentTurn, sendAgentTurnStream, type AgentTurnEvent } from '../../api/agentChat'
import { apiMode } from '../../api/client'
import { api } from '../../lib/api'
import type { ProviderStatusResponse } from '../../types/api'
import { USER_CANCEL_REASON } from '../../api/abortSignals'
import { ApiClientError } from '../../api/errors'
import { errorSnapshot } from '../../runtime/analysisErrors'
import { analysisRequestRegistry } from '../../runtime/analysisRequestRegistry'
import { MAX_RETRY_ATTEMPTS, retryBlockedReason, manualInterventionRetryBlockedReason } from '../../runtime/retryPolicy'
import { useAnalysisSessions } from '../../state/AnalysisSessionContext'
import { titleFromScenario } from '../../state/sessionFactory'
import type { AnalysisSession } from '../../state/sessionTypes'
import type { AnalysisRequestViewModel, AnalysisViewModel, FinalStatus } from '../../types/analysis'
import { Composer, type ComposerInput } from './Composer'
import { ConversationThread, type ChatMessage } from './ConversationThread'
import { EvidenceRiskPanel } from './EvidenceRiskPanel'
import { MaterialsTaskPanel } from './MaterialsTaskPanel'
import { LoadingState } from './shared'
import { WorkspaceTopBar } from './WorkspaceTopBar'
import {
  buildRequirementLabels,
  pipelineJurisdiction,
} from './requirementPresentation'
import { downloadExport } from '../../api/pipeline'
import { aggregateAgentPolicyCitations } from './policy/agentCitationEvidence'

type PageState =
  | 'idle'
  | 'submitting'
  | 'cancelling'
  | 'cancelled'
  | 'interrupted'
  | 'error'
  | 'completed'
  | 'waiting_for_human'
  | 'needs_more_information'
  | 'manual_intervention_required'
  | 'failed'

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

function summarizeAnalysis(analysis: AnalysisViewModel | null): string | null {
  if (!analysis) return null
  const suggestions = analysis.coordinationSuggestions.slice(0, 3).map((item) => item.suggestedAction).join('；')
  return [
    `当前分析状态：${analysis.finalStatus}`,
    `需求 ${analysis.requirementIds.length} 条，关系 ${analysis.relations.length} 项，待确认问题 ${analysis.issues.length} 项`,
    suggestions ? `协调建议：${suggestions}` : null,
  ].filter(Boolean).join('。')
}

export function AgentWorkspace({
  requestedSessionId,
  onRouteChange,
  onOpenFiles,
}: {
  requestedSessionId?: string | null
  onRouteChange?: (sessionId: string, replace?: boolean) => void
  onOpenFiles?: () => void
}) {
  const {
    initialized,
    sessions,
    currentSession,
    currentSessionId,
    persistenceMessage,
    createSession,
    selectSession,
    appendMessages,
    startRun,
    markRunAnalyzing,
    completeRun,
    completeConversationTurn,
    failRun,
    beginCancellation,
    finishCancellation,
    retryRun,
    recordReview,
    renameSession,
  } = useAnalysisSessions()
  const [liveEvents, setLiveEvents] = useState<AgentTurnEvent[]>([])
  const [exporting, setExporting] = useState<'word' | 'excel' | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  // Recording Blocker Fix: real runtime provider metadata (DeepSeek vs offline),
  // fetched from the backend so the UI reflects the actual model — not a
  // hardcoded label.
  const [providerStatus, setProviderStatus] = useState<ProviderStatusResponse | null>(null)

  useEffect(() => {
    let active = true
    void api.getProviderStatus()
      .then((status) => { if (active) setProviderStatus(status) })
      .catch(() => { /* Provider discovery is non-blocking for the workspace. */ })
    return () => { active = false }
  }, [])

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
  const busy = activeRun?.status === 'submitting' || activeRun?.status === 'analyzing' || activeRun?.status === 'cancelling'
  // One-shot pipeline runs cannot be retried through the hybrid-only endpoint;
  // the run request carries a marker so the UI never offers a broken re-run.
  const isPipelineRun = activeRun?.requestSnapshot?.pipelineSource === true
  const error = activeRun?.status === 'failed' ? activeRun.errorSnapshot?.safeMessage ?? activeRun.errorMessage : null
  const pageState: PageState = error
    ? 'error'
    : busy
      ? activeRun?.status === 'cancelling' ? 'cancelling' : 'submitting'
      : activeRun?.status === 'cancelled'
        ? 'cancelled'
        : activeRun?.status === 'interrupted'
          ? 'interrupted'
      : !analysis
        ? 'idle'
        : finalStatusToPageState(analysis.finalStatus)

  const handleSubmit = async (input: ComposerInput) => {
    if (busy) return
    const sessionId = session.sessionId
    const request: AnalysisRequestViewModel = {
      requirementIds: analysis?.requirementIds ?? [],
      enableSemanticAnalysis: true,
      enablePolicyEvidence: true,
      requireHumanConfirmation: true,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: true,
      pipelineSource: true,
    }
    const submittedAt = new Date().toISOString()
    const runId = startRun(sessionId, request)
    if (!runId) return
    if (session.title === '新分析') renameSession(sessionId, titleFromScenario(input.message))
    appendMessages(sessionId, [
      { id: `u-${submittedAt}`, kind: 'user', content: input.message, timestamp: submittedAt },
    ], true)
    setLiveEvents([])
    const controller = new AbortController()
    analysisRequestRegistry.register(sessionId, runId, controller)
    try {
      markRunAnalyzing(sessionId, runId)
      const agentRequest = {
        conversationId: sessionId,
        message: input.message,
        history: session.messages
          .filter((message) => message.kind === 'user' || message.kind === 'assistant')
          .slice(-24)
          .map((message) => ({ role: message.kind as 'user' | 'assistant', content: message.content })),
        analysisSummary: summarizeAnalysis(analysis),
      }
      const result = apiMode === 'real'
        ? await sendAgentTurnStream(agentRequest, (event) => {
          setLiveEvents((current) => {
            const existingIndex = current.findIndex(
              (item) => item.kind === event.kind && item.label === event.label && item.toolName === event.toolName,
            )
            if (existingIndex < 0) return [...current, event]
            return current.map((item, index) => index === existingIndex ? event : item)
          })
        }, { signal: controller.signal })
        : await sendAgentTurn(agentRequest, { signal: controller.signal })
      const finishedAt = new Date().toISOString()
      const requirementLabels = result.pipeline ? buildRequirementLabels(result.pipeline) : undefined
      const responseMessage: ChatMessage = {
        id: `a-${finishedAt}`,
        kind: 'assistant',
        content: result.answer,
        timestamp: finishedAt,
        events: result.events,
        citations: result.citations,
        action: result.action,
        analysisId: result.pipeline?.analysis.analysisId,
        requirementLabels,
        jurisdictionId: pipelineJurisdiction(result.pipeline),
      }
      if (result.pipeline) completeRun(sessionId, runId, result.pipeline.analysis, [responseMessage])
      else completeConversationTurn(sessionId, runId, [responseMessage])
    } catch (caught) {
      const message = caught instanceof ApiClientError
        ? `[${caught.code}] ${caught.message}`
        : `Agent 请求失败：${String(caught)}`
      if (controller.signal.aborted) {
        finishCancellation(sessionId, runId)
      } else {
        failRun(sessionId, runId, errorSnapshot(caught))
        appendMessages(sessionId, [{ id: `e-${new Date().toISOString()}`, kind: 'error', content: message, timestamp: new Date().toISOString() }], true)
      }
    } finally {
      setLiveEvents([])
      analysisRequestRegistry.release(sessionId, runId)
    }
  }

  const handleCancel = () => {
    if (!activeRun || !window.confirm('停止等待当前响应？这不会确认后端同步任务已停止。')) return
    if (beginCancellation(session.sessionId, activeRun.runId)) {
      analysisRequestRegistry.abort(session.sessionId, activeRun.runId, USER_CANCEL_REASON)
      finishCancellation(session.sessionId, activeRun.runId)
    }
  }

  const createTask = () => {
    const created = createSession()
    onRouteChange?.(created.sessionId)
  }

  const selectTask = (sessionId: string) => {
    selectSession(sessionId)
    onRouteChange?.(sessionId)
  }

  const handleExport = async (format: 'word' | 'excel') => {
    setExporting(format)
    setExportError(null)
    try {
      await downloadExport(session.sessionId, format)
    } catch (caught) {
      setExportError(caught instanceof Error ? caught.message : '导出失败，请稍后重试')
    } finally {
      setExporting(null)
    }
  }

  const canExport = (() => {
    if (!analysis) return false
    if (!analysis.requirementIds || analysis.requirementIds.length === 0) return false
    return true
  })()

  const handleRetry = () => {
    if (!activeRun || activeRun.requestSnapshot?.pipelineSource) return
    const next = retryRun(session.sessionId, activeRun.runId)
    if (!next) return
    const controller = new AbortController()
    analysisRequestRegistry.register(session.sessionId, next.runId, controller)
    markRunAnalyzing(session.sessionId, next.runId)
    void analyzeHybrid(next.request, { signal: controller.signal })
      .then((result) => completeRun(session.sessionId, next.runId, result, buildResultMessages(result, new Date().toISOString())))
      .catch((caught) => {
        if (controller.signal.aborted) finishCancellation(session.sessionId, next.runId)
        else failRun(session.sessionId, next.runId, errorSnapshot(caught))
      })
      .finally(() => analysisRequestRegistry.release(session.sessionId, next.runId))
  }

  const visibleMessages = session.messages.filter((message) => !message.id.startsWith('welcome-'))
  const currentAnalysisMessage = analysis
    ? [...session.messages].reverse().find((message) => message.analysisId === analysis.analysisId)
    : undefined
  const currentRequirementLabels = currentAnalysisMessage?.requirementLabels ?? {}
  const currentJurisdiction = currentAnalysisMessage?.jurisdictionId ?? null
  const referencedDocumentIds = analysis
    ? [...new Set(analysis.semanticDecisions.flatMap((decision) => decision.policyEvidenceRefs.map((reference) => reference.documentId)))]
    : []
  const agentPolicyEvidence = aggregateAgentPolicyCitations(
    session.messages.flatMap((message) => message.citations ?? []),
  )

  const runNotice = (() => {
    if (pageState === 'cancelling') return <div className="workspace-run-notice"><strong>正在停止等待</strong><span>本轮状态将在请求结束后更新。</span></div>
    if (pageState === 'cancelled') return <div className="workspace-run-notice workspace-run-notice--warning"><strong>已停止等待响应</strong><span>后端同步任务可能仍在执行。</span></div>
    if (pageState === 'interrupted') return <div className="workspace-run-notice workspace-run-notice--warning"><strong>分析已中断</strong><span>{activeRun?.errorMessage}</span></div>
    if (pageState === 'error') return <div className="workspace-run-notice workspace-run-notice--danger"><strong>分析请求失败</strong><span>{error}</span></div>
    if (pageState === 'failed') return <div className="workspace-run-notice workspace-run-notice--danger"><strong>分析执行失败</strong><span>{analysis?.errorCode ?? activeRun?.errorCode}</span></div>
    return null
  })()

  return (
    <div className="page page--workspace">
      <WorkspaceTopBar
        sessions={sessions}
        currentSessionId={session.sessionId}
        providerStatus={providerStatus}
        onSelectSession={selectTask}
        onOpenKnowledge={onOpenFiles}
      />
      <div className="government-workspace-grid">
        <MaterialsTaskPanel
          sessions={sessions}
          currentSessionId={session.sessionId}
          onCreate={createTask}
          onSelect={selectTask}
          onOpenFiles={onOpenFiles}
          currentJurisdiction={currentJurisdiction}
          referencedDocumentIds={referencedDocumentIds}
        />
        <section className="agent-main" aria-label="Agent 主交互区">
          {persistenceMessage && <div className="workspace-persistence-note" role="status">{persistenceMessage}</div>}
          {runNotice}
          {activeRun && <section className="workspace-run-controls" aria-label="运行控制">
        {busy && <button type="button" onClick={handleCancel} disabled={activeRun.status === 'cancelling'}>停止等待</button>}
        {['failed', 'interrupted', 'cancelled'].includes(activeRun.status) && <>
          <button type="button" onClick={handleRetry} disabled={isPipelineRun || !activeRun.requestSnapshot || activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS || Boolean(activeRun.errorSnapshot && retryBlockedReason(activeRun.errorSnapshot.kind))}>重新执行</button>
          {isPipelineRun && <small>一条龙分析不支持直接重跑，请重新提交对话需求。</small>}
          {activeRun.errorSnapshot && retryBlockedReason(activeRun.errorSnapshot.kind) && <small>{retryBlockedReason(activeRun.errorSnapshot.kind)}</small>}
          {activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS && <small>已达到连续重试上限，请新建分析。</small>}
        </>}
        {activeRun.status === 'needs_more_information' && <>
          <button type="button" onClick={handleRetry} disabled={isPipelineRun || !activeRun.requestSnapshot || activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS}>重新分析原请求</button>
          {isPipelineRun && <small>一条龙分析不支持直接重跑，请重新提交对话需求。</small>}
          {activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS && <small>已达到连续重试上限，请新建分析。</small>}
        </>}
        {activeRun.status === 'manual_intervention_required' && (() => {
          const blocked = manualInterventionRetryBlockedReason(session.analysis?.errorCode ?? null)
          return <>
            <button type="button" onClick={handleRetry} disabled={isPipelineRun || !activeRun.requestSnapshot || activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS || Boolean(blocked)}>重新执行分析</button>
            <button type="button" onClick={createTask}>新建分析</button>
            {isPipelineRun && <small>一条龙分析不支持直接重跑，请重新提交对话需求。</small>}
            {blocked && <small>{blocked}</small>}
            {activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS && <small>已达到连续重试上限，请新建分析。</small>}
          </>
        })()}
          </section>}
          <ConversationThread messages={visibleMessages} liveEvents={liveEvents} analysis={analysis} />
          {canExport && (
            <section className="export-actions" aria-label="导出操作">
              <button
                type="button"
                className="export-btn"
                onClick={() => void handleExport('word')}
                disabled={exporting !== null}
              >
                {exporting === 'word' ? '生成中…' : (
                  <>
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /><line x1="16" y1="13" x2="8" y2="13" /><line x1="16" y1="17" x2="8" y2="17" /></svg>
                    导出 Word 报告
                  </>
                )}
              </button>
              <button
                type="button"
                className="export-btn"
                onClick={() => void handleExport('excel')}
                disabled={exporting !== null}
              >
                {exporting === 'excel' ? '生成中…' : (
                  <>
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2" /><line x1="3" y1="9" x2="21" y2="9" /><line x1="3" y1="15" x2="21" y2="15" /><line x1="9" y1="3" x2="9" y2="21" /></svg>
                    导出 Excel 清单
                  </>
                )}
              </button>
              {exportError && <p className="export-error" role="alert">{exportError}</p>}
            </section>
          )}
          <Composer onSubmit={handleSubmit} disabled={busy} onOpenFiles={onOpenFiles} />
        </section>
        <EvidenceRiskPanel
          analysis={analysis}
          session={session}
          run={activeRun}
          requirementLabels={currentRequirementLabels}
          agentPolicyEvidence={agentPolicyEvidence}
          providerStatus={providerStatus}
          onRecord={(input) => activeRun && recordReview(session.sessionId, activeRun.runId, input)}
        />
      </div>
    </div>
  )
}
