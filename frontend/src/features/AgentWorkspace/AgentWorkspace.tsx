import { useEffect } from 'react'

import { analyzeHybrid } from '../../api/hybridAnalysis'
import { runPipeline } from '../../api/pipeline'
import { apiMode } from '../../api/client'
import { USER_CANCEL_REASON } from '../../api/abortSignals'
import { ApiClientError } from '../../api/errors'
import { errorSnapshot } from '../../runtime/analysisErrors'
import { analysisRequestRegistry } from '../../runtime/analysisRequestRegistry'
import { MAX_RETRY_ATTEMPTS, retryBlockedReason, manualInterventionRetryBlockedReason } from '../../runtime/retryPolicy'
import { useAnalysisSessions } from '../../state/AnalysisSessionContext'
import { titleFromScenario } from '../../state/sessionFactory'
import type { AnalysisSession } from '../../state/sessionTypes'
import type { AnalysisRequestViewModel, AnalysisViewModel, FinalStatus } from '../../types/analysis'
import { AnalysisPanel } from './AnalysisPanel'
import { Composer, type ComposerInput } from './Composer'
import { ConversationThread, type ChatMessage } from './ConversationThread'
import { ConnectionBadge, EmptyState, ErrorState, LoadingState } from './shared'
import { WorkflowStepList } from './WorkflowStepList'
import { HumanReviewPanel } from './HumanReviewPanel'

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

const DEFAULT_IDS = ['REQ-2026-001', 'REQ-2026-002']

function formatSessionTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function TaskRail({
  sessions,
  currentSessionId,
  onCreate,
  onSelect,
}: {
  sessions: AnalysisSession[]
  currentSessionId: string | null
  onCreate: () => void
  onSelect: (sessionId: string) => void
}) {
  return (
    <aside className="task-rail" aria-label="材料与任务">
      <header className="task-rail__header">
        <div><p className="eyebrow">TASK CONTEXT</p><h2>材料与任务</h2></div>
        <button type="button" className="task-rail__new" onClick={onCreate}>新建</button>
      </header>
      <section className="task-rail__materials" aria-label="本次分析材料">
        <div className="task-rail__section-title"><strong>本次分析</strong><span>合成演示</span></div>
        <p>当前工作台仅使用公开改写或合成需求。不会上传真实敏感材料，也不会伪造政策结论。</p>
        <ul>
          <li><span aria-hidden="true">▣</span><div><strong>需求场景</strong><small>由对话或联调场景生成</small></div></li>
          <li><span aria-hidden="true">⌁</span><div><strong>政策证据</strong><small>仅展示可追溯的返回证据</small></div></li>
        </ul>
      </section>
      <section className="task-rail__history" aria-label="分析会话">
        <div className="task-rail__section-title"><strong>历史任务</strong><span>{sessions.length}</span></div>
        <div className="task-rail__history-list">
          {sessions.length === 0 ? <p>尚无本地分析会话。</p> : sessions.map((candidate) => (
            <button
              type="button"
              key={candidate.sessionId}
              className={candidate.sessionId === currentSessionId ? 'task-rail__session task-rail__session--active' : 'task-rail__session'}
              aria-current={candidate.sessionId === currentSessionId ? 'page' : undefined}
              onClick={() => onSelect(candidate.sessionId)}
            >
              <strong>{candidate.title}</strong>
              <small>{candidate.dataSource === 'mock' ? '模拟数据' : '真实接口·Fake 后端'} · {formatSessionTime(candidate.updatedAt)}</small>
            </button>
          ))}
        </div>
      </section>
      <p className="task-rail__notice">会话仅保存在当前浏览器，不会自动同步到其他设备。</p>
    </aside>
  )
}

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
    beginCancellation,
    finishCancellation,
    retryRun,
    recordReview,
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

    // P2-6A one-shot pipeline: natural-language requirements -> extraction ->
    // hybrid conflict analysis -> policy evidence -> exportable report.
    if (input.mode === 'pipeline') {
      const pipelineRequest: AnalysisRequestViewModel = {
        requirementIds: [],
        enableSemanticAnalysis: input.enableSemantic,
        enablePolicyEvidence: input.enablePolicy,
        requireHumanConfirmation: input.requireHuman,
        maxLlmCalls: null,
        maxToolCalls: null,
        maxWorkflowSteps: null,
        includeInformationGaps: true,
        pipelineSource: true,
      }
      const submittedAt = new Date().toISOString()
      const runId = startRun(sessionId, pipelineRequest)
      if (!runId) return
      if (session.title === '新分析') renameSession(sessionId, '对话需求分析')
      appendMessages(sessionId, [
        { id: `u-${submittedAt}`, kind: 'user', content: input.scenario, timestamp: submittedAt },
        { id: `s-${submittedAt}`, kind: 'system_status', content: `已接收 ${input.requirements.length} 条自然语言需求，正在单轮抽取并执行混合冲突分析（确定性规则 + ${input.enablePolicy ? '政策证据' : ''}）。`, timestamp: submittedAt },
      ], true)
      const controller = new AbortController()
      analysisRequestRegistry.register(sessionId, runId, controller)
      try {
        markRunAnalyzing(sessionId, runId)
        const result = await runPipeline(
          {
            requirements: input.requirements,
            enableSemanticAnalysis: input.enableSemantic,
            enablePolicyEvidence: input.enablePolicy,
            requireHumanConfirmation: input.requireHuman,
          },
          { signal: controller.signal },
        )
        const draftsSummary = result.sessions
          .map((item) => `${item.draft.title}（${item.draft.scenarioType} · ${item.draft.departmentAlias}）`)
          .join('；')
        const finishedAt = new Date().toISOString()
        const messages: ChatMessage[] = [
          { id: `d-${finishedAt}`, kind: 'assistant', content: `已抽取 ${result.sessions.length} 条结构化需求：${draftsSummary}。`, timestamp: finishedAt },
          ...buildResultMessages(result.analysis, finishedAt),
        ]
        if (result.notes.length > 0) {
          messages.push({ id: `n-${finishedAt}`, kind: 'assistant', content: `说明：${result.notes.join(' ')}`, timestamp: finishedAt })
        }
        completeRun(sessionId, runId, result.analysis, messages)
      } catch (caught) {
        const message = caught instanceof ApiClientError ? caught.message : '分析请求失败，请稍后重试。'
        if (controller.signal.aborted) {
          finishCancellation(sessionId, runId)
        } else {
          failRun(sessionId, runId, errorSnapshot(caught))
          appendMessages(sessionId, [{ id: `e-${new Date().toISOString()}`, kind: 'error', content: message, timestamp: new Date().toISOString() }], true)
        }
      } finally {
        analysisRequestRegistry.release(sessionId, runId)
      }
      return
    }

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
    const runId = startRun(sessionId, request)
    if (!runId) return
    if (session.title === '新分析') renameSession(sessionId, titleFromScenario(input.scenario))
    appendMessages(sessionId, [
      { id: `u-${submittedAt}`, kind: 'user', content: input.scenario || `分析需求：${requirementIds.join('、')}`, timestamp: submittedAt },
      { id: `s-${submittedAt}`, kind: 'system_status', content: `已接收 ${requirementIds.length} 条需求，启动混合冲突分析工作流（确定性规则 + 语义模型${input.enablePolicy ? ' + 政策证据' : ''}）。`, timestamp: submittedAt },
    ], true)
    const controller = new AbortController()
    analysisRequestRegistry.register(sessionId, runId, controller)
    try {
      markRunAnalyzing(sessionId, runId)
      const result = await analyzeHybrid(request, { signal: controller.signal })
      completeRun(sessionId, runId, result, buildResultMessages(result, new Date().toISOString()))
    } catch (caught) {
      const message = caught instanceof ApiClientError ? caught.message : '分析请求失败，请稍后重试。'
      if (controller.signal.aborted) {
        finishCancellation(sessionId, runId)
      } else {
        failRun(sessionId, runId, errorSnapshot(caught))
        appendMessages(sessionId, [{ id: `e-${new Date().toISOString()}`, kind: 'error', content: message, timestamp: new Date().toISOString() }], true)
      }
    } finally {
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

  const renderRight = () => {
    switch (pageState) {
      case 'idle': return <EmptyState title="尚未开始分析" hint="在左侧描述需求场景并提交，右侧将展示结构化分析结果。" />
      case 'submitting': return <LoadingState label="正在执行混合冲突分析…" />
      case 'cancelling': return <LoadingState label="正在停止等待响应…" />
      case 'cancelled': return <ErrorState title="已停止等待响应" detail="后端同步任务可能仍在执行。" />
      case 'interrupted': return <ErrorState title="分析已中断" detail={activeRun?.errorMessage ?? undefined} />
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
      {activeRun && <section className="ws-run-controls" aria-label="运行控制">
        <span>当前运行：<code>{activeRun.runId.slice(0, 8)}</code>{activeRun.retryAttempt > 0 ? ` · 第 ${activeRun.retryAttempt} 次重试` : ''}</span>
        <small>运行历史：{session.runs.map((run) => `${run.retryAttempt > 0 ? `第 ${run.retryAttempt} 次重试` : '原始运行'}（${run.status}）`).join(' → ')}</small>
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
            <button type="button" onClick={() => createSession()}>新建分析</button>
            <button type="button" onClick={() => undefined}>保持待处理</button>
            {isPipelineRun && <small>一条龙分析不支持直接重跑，请重新提交对话需求。</small>}
            {blocked && <small>{blocked}</small>}
            {activeRun.retryAttempt >= MAX_RETRY_ATTEMPTS && <small>已达到连续重试上限，请新建分析。</small>}
          </>
        })()}
      </section>}
      <div className="task-workbench">
        <TaskRail sessions={sessions} currentSessionId={currentSessionId} onCreate={createTask} onSelect={selectTask} />
        <section className="task-workbench__main" aria-label="Agent 对话主流程">
          <WorkflowStepList traces={analysis?.nodeTraces ?? []} finalStatus={analysis?.finalStatus ?? null} busy={busy} />
          <section className="ws-column ws-column--conversation" aria-label="Agent 对话">
            <ConversationThread messages={session.messages} />
            <Composer onSubmit={handleSubmit} disabled={busy} />
          </section>
        </section>
        <aside className="task-workbench__insights" aria-label="证据与风险">
          <header className="task-workbench__insights-head"><div><p className="eyebrow">EVIDENCE & RISK</p><h2>证据与风险</h2></div><span>{analysis ? `${analysis.relations.length + analysis.issues.length} 项` : '等待分析'}</span></header>
          {analysis && <div className="task-workbench__summary"><span>关系 {analysis.relations.length}</span><span>待澄清 {analysis.issues.length}</span><span>建议 {analysis.coordinationSuggestions.length}</span></div>}
          <div className="ws-column ws-column--results">{renderRight()}{activeRun && <HumanReviewPanel session={session} run={activeRun} analysis={analysis} onRecord={(input) => recordReview(session.sessionId, activeRun.runId, input)} />}</div>
        </aside>
      </div>
    </div>
  )
}
