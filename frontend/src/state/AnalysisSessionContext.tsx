import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import type { AnalysisRequestViewModel, AnalysisViewModel } from '../types/analysis'
import type { ChatMessage } from '../features/AgentWorkspace/ConversationThread'
import type { AnalysisSessionRepository } from '../persistence/analysisSessionRepository'
import { InMemorySessionRepository } from '../persistence/inMemorySessionRepository'
import { IndexedDbSessionRepository } from '../persistence/indexedDbSessionRepository'
import { SessionPersistenceError } from '../persistence/persistenceErrors'
import { createAnalysisSession } from './sessionFactory'
import { analysisRequestRegistry } from '../runtime/analysisRequestRegistry'
import { MAX_RETRY_ATTEMPTS, isRetryableKind, manualInterventionRetryBlockedReason } from '../runtime/retryPolicy'
import { userAbortSnapshot } from '../runtime/analysisErrors'
import { PAGE_LIFECYCLE_REASON, SESSION_DELETE_REASON } from '../api/abortSignals'
import {
  MAX_RUNS_PER_SESSION,
  MAX_SESSIONS,
  currentRun,
  type AnalysisRunStatus,
  type AnalysisRun,
  type AnalysisSession,
  type AnalysisTabId,
  type HumanReviewRecord,
  type ReviewDecision,
  type ReviewType,
  type SessionSummary,
} from './sessionTypes'

type PersistenceStatus = 'saved' | 'saving' | 'save_failed' | 'unavailable'

interface SessionActions {
  createSession: (title?: string) => AnalysisSession
  selectSession: (sessionId: string) => void
  renameSession: (sessionId: string, title: string) => void
  deleteSession: (sessionId: string) => void
  clearSessions: () => void
  appendMessages: (sessionId: string, messages: ChatMessage[], critical?: boolean) => void
  startRun: (sessionId: string, request: AnalysisRequestViewModel, retryOfRunId?: string | null) => string | null
  markRunAnalyzing: (sessionId: string, runId: string) => void
  completeRun: (sessionId: string, runId: string, analysis: AnalysisViewModel, messages: ChatMessage[]) => void
  completeConversationTurn: (sessionId: string, runId: string, messages: ChatMessage[]) => void
  failRun: (sessionId: string, runId: string, snapshot: AnalysisRun['errorSnapshot']) => void
  beginCancellation: (sessionId: string, runId: string) => boolean
  finishCancellation: (sessionId: string, runId: string) => void
  retryRun: (sessionId: string, runId: string) => { runId: string; request: AnalysisRequestViewModel } | null
  recordReview: (sessionId: string, runId: string, input: { reviewType: ReviewType; decision: ReviewDecision; comment: string; supplementalInformation?: HumanReviewRecord['supplementalInformation']; relatedEvidenceIds?: string[]; relatedRelationIds?: string[] }) => void
  setActiveTab: (sessionId: string, tab: AnalysisTabId) => void
}

interface AnalysisSessionContextValue extends SessionActions {
  initialized: boolean
  sessions: AnalysisSession[]
  corruptedSessions: SessionSummary[]
  currentSessionId: string | null
  currentSession: AnalysisSession | null
  persistenceStatus: PersistenceStatus
  persistenceMessage: string | null
}

const AnalysisSessionContext = createContext<AnalysisSessionContextValue | null>(null)
const CURRENT_SESSION_KEY = 'low-altitude-analysis-current-session'
const SAVE_DEBOUNCE_MS = 350

function defaultRepository(): AnalysisSessionRepository {
  return 'indexedDB' in globalThis ? new IndexedDbSessionRepository() : new InMemorySessionRepository()
}

function sortSessions(sessions: AnalysisSession[]): AnalysisSession[] {
  return [...sessions].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
}

function pruneSessions(sessions: AnalysisSession[], currentSessionId: string | null): AnalysisSession[] {
  if (sessions.length <= MAX_SESSIONS) return sessions
  const removable = sortSessions(sessions)
    .reverse()
    .filter((session) => session.sessionId !== currentSessionId && currentRun(session)?.status !== 'waiting_for_human')
  const removeIds = new Set(removable.slice(0, sessions.length - MAX_SESSIONS).map((session) => session.sessionId))
  return sessions.filter((session) => !removeIds.has(session.sessionId))
}

function now(): string { return new Date().toISOString() }

function safeStoredCurrent(): string | null {
  try { return localStorage.getItem(CURRENT_SESSION_KEY) } catch { return null }
}

function storeCurrent(sessionId: string | null): void {
  try {
    if (sessionId) localStorage.setItem(CURRENT_SESSION_KEY, sessionId)
    else localStorage.removeItem(CURRENT_SESSION_KEY)
  } catch { /* UI preference storage is best effort only. */ }
}

export function AnalysisSessionProvider({ children, repository }: { children: ReactNode; repository?: AnalysisSessionRepository }) {
  const startsInMemory = !('indexedDB' in globalThis)
  const [bootstrapSession] = useState<AnalysisSession | null>(() => startsInMemory ? createAnalysisSession() : null)
  const initialSessions = bootstrapSession ? [bootstrapSession] : []
  const repositoryRef = useRef(repository ?? defaultRepository())
  const sessionsRef = useRef<AnalysisSession[]>(initialSessions)
  const currentIdRef = useRef<string | null>(bootstrapSession?.sessionId ?? null)
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const writeChainRef = useRef(Promise.resolve())
  const deletedSessionIdsRef = useRef(new Set<string>())
  const [sessions, setSessions] = useState<AnalysisSession[]>(initialSessions)
  const [corruptedSessions, setCorruptedSessions] = useState<SessionSummary[]>([])
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(bootstrapSession?.sessionId ?? null)
  const [initialized, setInitialized] = useState(startsInMemory)
  const [persistenceStatus, setPersistenceStatus] = useState<PersistenceStatus>(startsInMemory ? 'unavailable' : 'saved')
  const [persistenceMessage, setPersistenceMessage] = useState<string | null>(startsInMemory ? '当前浏览器不支持本地会话存储，刷新后不会恢复。' : null)

  const save = useCallback(async (session: AnalysisSession) => {
    setPersistenceStatus('saving')
    writeChainRef.current = writeChainRef.current.then(async () => {
      if (deletedSessionIdsRef.current.has(session.sessionId)) return
      try {
        await repositoryRef.current.saveSession(session)
        setPersistenceStatus('saved')
        setPersistenceMessage(null)
      } catch (error) {
        const persistenceError = error instanceof SessionPersistenceError ? error : null
        setPersistenceStatus(persistenceError?.code === 'UNAVAILABLE' ? 'unavailable' : 'save_failed')
        setPersistenceMessage(persistenceError?.message ?? '本地会话保存失败，当前页面仍可继续使用。')
      }
    })
    await writeChainRef.current
  }, [])

  const scheduleSave = useCallback((session: AnalysisSession, critical = false) => {
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    if (critical) {
      void save(session)
      return
    }
    saveTimerRef.current = setTimeout(() => void save(session), SAVE_DEBOUNCE_MS)
  }, [save])

  const queueDelete = useCallback((sessionId: string, failureMessage: string) => {
    deletedSessionIdsRef.current.add(sessionId)
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    writeChainRef.current = writeChainRef.current.then(async () => {
      try { await repositoryRef.current.deleteSession(sessionId) } catch {
        setPersistenceStatus('save_failed')
        setPersistenceMessage(failureMessage)
      }
    })
  }, [])

  const commit = useCallback((nextSessions: AnalysisSession[], nextCurrentId = currentIdRef.current) => {
    const ordered = sortSessions(nextSessions)
    sessionsRef.current = ordered
    currentIdRef.current = nextCurrentId
    setSessions(ordered)
    setCurrentSessionId(nextCurrentId)
    storeCurrent(nextCurrentId)
  }, [])

  useEffect(() => {
    if (startsInMemory) {
      return () => {
        if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
      }
    }
    let active = true
    const hydrate = async () => {
      try {
        const summaries = await repositoryRef.current.listSessions()
        const corrupted = summaries.filter((summary) => summary.isCorrupted)
        setCorruptedSessions(corrupted)
        const loaded = (await Promise.all(summaries.filter((summary) => !summary.isCorrupted).map(async (summary) => {
          try { return await repositoryRef.current.getSession(summary.sessionId) } catch { return null }
        })))
          .filter((session): session is AnalysisSession => session !== null)
        if (!active) return
        const stored = safeStoredCurrent()
        const selected = loaded.some((session) => session.sessionId === stored) ? stored : loaded[0]?.sessionId ?? null
        commit(loaded, selected)
      } catch {
        if (active) {
          setPersistenceStatus('unavailable')
          setPersistenceMessage('本地会话存储不可用，当前会话不会在刷新后恢复。')
        }
      } finally {
        if (active) setInitialized(true)
      }
    }
    void hydrate()
    return () => {
      active = false
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    }
  }, [commit, startsInMemory])

  const mutate = useCallback((sessionId: string, change: (session: AnalysisSession) => AnalysisSession | null, critical = false): AnalysisSession | null => {
    const old = sessionsRef.current.find((session) => session.sessionId === sessionId)
    if (!old) return null
    const changed = change(old)
    if (!changed) return null
    const next = sessionsRef.current.map((session) => session.sessionId === sessionId ? changed : session)
    commit(next)
    scheduleSave(changed, critical)
    return changed
  }, [commit, scheduleSave])

  const createSession = useCallback((title?: string) => {
    const created = createAnalysisSession(title)
    deletedSessionIdsRef.current.delete(created.sessionId)
    const next = pruneSessions([...sessionsRef.current, created], created.sessionId)
    const evicted = sessionsRef.current.filter((session) => !next.some((kept) => kept.sessionId === session.sessionId))
    commit(next, created.sessionId)
    void save(created)
    evicted.forEach((session) => queueDelete(session.sessionId, '本地会话清理失败，请重试。'))
    return created
  }, [commit, queueDelete, save])

  const selectSession = useCallback((sessionId: string) => {
    mutate(sessionId, (session) => ({ ...session, lastOpenedAt: now() }))
    currentIdRef.current = sessionId
    setCurrentSessionId(sessionId)
    storeCurrent(sessionId)
  }, [mutate])

  const renameSession = useCallback((sessionId: string, title: string) => {
    const clean = title.trim().slice(0, 80)
    if (!clean) return
    mutate(sessionId, (session) => ({ ...session, title: clean, updatedAt: now() }), true)
  }, [mutate])

  const deleteSession = useCallback((sessionId: string) => {
    analysisRequestRegistry.abortAllForSession(sessionId, SESSION_DELETE_REASON)
    const remaining = sessionsRef.current.filter((session) => session.sessionId !== sessionId)
    const nextId = currentIdRef.current === sessionId ? remaining[0]?.sessionId ?? null : currentIdRef.current
    commit(remaining, nextId)
    setCorruptedSessions((previous) => previous.filter((session) => session.sessionId !== sessionId))
    queueDelete(sessionId, '本地会话删除失败，请重试。')
  }, [commit, queueDelete])

  const clearSessions = useCallback(() => {
    analysisRequestRegistry.abortAll(PAGE_LIFECYCLE_REASON)
    sessionsRef.current.forEach((session) => deletedSessionIdsRef.current.add(session.sessionId))
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    commit([], null)
    setCorruptedSessions([])
    writeChainRef.current = writeChainRef.current.then(async () => {
      try { await repositoryRef.current.clearSessions() } catch {
        setPersistenceStatus('save_failed')
        setPersistenceMessage('本地历史清理失败，请重试。')
      }
    })
  }, [commit])

  const appendMessages = useCallback((sessionId: string, messagesToAdd: ChatMessage[], critical = false) => {
    mutate(sessionId, (session) => ({ ...session, messages: [...session.messages, ...messagesToAdd], updatedAt: now() }), critical)
  }, [mutate])

  const startRun = useCallback((sessionId: string, request: AnalysisRequestViewModel, retryOfRunId: string | null = null): string | null => {
    const existing = sessionsRef.current.find((session) => session.sessionId === sessionId)
    if (!existing || ['submitting', 'analyzing'].includes(currentRun(existing)?.status ?? 'idle')) return null
    const runId = globalThis.crypto?.randomUUID?.() ?? `run-${Date.now()}-${Math.random().toString(16).slice(2)}`
    const previous = retryOfRunId ? existing.runs.find((run) => run.runId === retryOfRunId) : null
    const startedRun: AnalysisRun = {
      runId, status: 'submitting', startedAt: now(), finishedAt: null, errorCode: null, errorMessage: null,
      errorSnapshot: null, requestSnapshot: request, retryOfRunId,
      retryAttempt: previous ? previous.retryAttempt + 1 : 0,
      cancellation: null, reviewRecordIds: [], userActionHistory: [],
    }
    mutate(sessionId, (session) => ({
      ...session,
      updatedAt: now(),
      runs: [...session.runs, startedRun].slice(-MAX_RUNS_PER_SESSION),
    }), true)
    return runId
  }, [mutate])

  const updateMatchingRun = useCallback((sessionId: string, runId: string, status: AnalysisRunStatus, changes: Partial<Pick<AnalysisSession, 'analysis'>> & { messages?: ChatMessage[]; errorMessage?: string; errorCode?: string; errorSnapshot?: AnalysisRun['errorSnapshot'] } = {}) => {
    mutate(sessionId, (session) => {
      const run = currentRun(session)
      if (!run || run.runId !== runId) return null
      if (status === 'analyzing' && run.status !== 'submitting') return null
      if (status !== 'analyzing' && !['submitting', 'analyzing'].includes(run.status)) return null
      return {
        ...session,
        updatedAt: now(),
        analysis: changes.analysis === undefined ? session.analysis : changes.analysis,
        messages: changes.messages ? [...session.messages, ...changes.messages] : session.messages,
        runs: [...session.runs.slice(0, -1), { ...run, status, finishedAt: ['submitting', 'analyzing'].includes(status) ? null : now(), errorCode: changes.errorCode ?? null, errorMessage: changes.errorMessage ?? null, errorSnapshot: changes.errorSnapshot ?? null }],
      }
    }, !['submitting', 'analyzing'].includes(status))
  }, [mutate])

  const markRunAnalyzing = useCallback((sessionId: string, runId: string) => updateMatchingRun(sessionId, runId, 'analyzing'), [updateMatchingRun])
  const completeRun = useCallback((sessionId: string, runId: string, analysis: AnalysisViewModel, messagesToAdd: ChatMessage[]) => updateMatchingRun(sessionId, runId, analysis.finalStatus, { analysis, messages: messagesToAdd }), [updateMatchingRun])
  const completeConversationTurn = useCallback((sessionId: string, runId: string, messagesToAdd: ChatMessage[]) => updateMatchingRun(sessionId, runId, 'completed', { messages: messagesToAdd }), [updateMatchingRun])
  const failRun = useCallback((sessionId: string, runId: string, snapshot: AnalysisRun['errorSnapshot']) => {
    if (!snapshot) return
    updateMatchingRun(sessionId, runId, 'failed', { errorMessage: snapshot.safeMessage, errorCode: snapshot.code, errorSnapshot: snapshot })
  }, [updateMatchingRun])

  const beginCancellation = useCallback((sessionId: string, runId: string): boolean => {
    const requestedAt = now()
    let changed = false
    mutate(sessionId, (session) => {
      const run = currentRun(session)
      if (!run || run.runId !== runId || !['submitting', 'analyzing'].includes(run.status)) return null
      const cancellation = { cancellationId: globalThis.crypto?.randomUUID?.() ?? `cancel-${Date.now()}`, sessionId, runId, requestedAt, acknowledgedAt: null, reason: 'user_requested_stop_waiting', scope: 'client_request_only' as const, clientRequestAborted: false, serverCancellationConfirmed: false as const, note: '仅停止浏览器等待；后端同步任务可能仍在执行。' }
      changed = true
      return { ...session, updatedAt: requestedAt, runs: [...session.runs.slice(0, -1), { ...run, status: 'cancelling', cancellation, userActionHistory: [...run.userActionHistory, cancellation.cancellationId] }], userActionAuditRecords: [...session.userActionAuditRecords, { actionId: cancellation.cancellationId, sessionId, runId, actionType: 'cancellation_requested', createdAt: requestedAt, summary: '用户请求停止等待响应', result: 'recorded', metadata: { serverCancellationConfirmed: false } }] }
    }, true)
    return changed
  }, [mutate])

  const finishCancellation = useCallback((sessionId: string, runId: string) => {
    mutate(sessionId, (session) => {
      const run = currentRun(session)
      if (!run || run.runId !== runId || run.status !== 'cancelling' || !run.cancellation) return null
      const acknowledgedAt = now()
      const cancellation = { ...run.cancellation, acknowledgedAt, clientRequestAborted: true }
      const snapshot = userAbortSnapshot(acknowledgedAt)
      return { ...session, updatedAt: acknowledgedAt, runs: [...session.runs.slice(0, -1), { ...run, status: 'cancelled', finishedAt: acknowledgedAt, cancellation, errorCode: snapshot.code, errorMessage: snapshot.safeMessage, errorSnapshot: snapshot }], userActionAuditRecords: [...session.userActionAuditRecords, { actionId: globalThis.crypto?.randomUUID?.() ?? `audit-${Date.now()}`, sessionId, runId, actionType: 'cancellation_completed', createdAt: acknowledgedAt, summary: '客户端已停止等待响应', result: 'completed', metadata: { serverCancellationConfirmed: false } }] }
    }, true)
  }, [mutate])

  const retryRun = useCallback((sessionId: string, runId: string): { runId: string; request: AnalysisRequestViewModel } | null => {
    const session = sessionsRef.current.find((candidate) => candidate.sessionId === sessionId)
    const run = session?.runs.find((candidate) => candidate.runId === runId)
    // Re-runnable statuses: terminal/interrupted runs AND the two review holding
    // states (needs_more_information / manual_intervention_required). A re-run
    // always spawns a NEW run from the original request snapshot; the source run
    // is never overwritten.
    const rerunnable =
      run?.status === 'interrupted'
      || run?.status === 'cancelled'
      || run?.status === 'failed'
      || run?.status === 'needs_more_information'
      || run?.status === 'manual_intervention_required'
    if (!session || !run?.requestSnapshot || !rerunnable || run.retryAttempt >= MAX_RETRY_ATTEMPTS) return null
    // Failed runs are only retryable when their error kind permits it.
    if (run.errorSnapshot && !isRetryableKind(run.errorSnapshot.kind)) return null
    // A manual-intervention run may only be re-executed for retryable causes
    // (tool / network / temporary service). Security-class blocks stay put.
    if (run.status === 'manual_intervention_required' && manualInterventionRetryBlockedReason(session.analysis?.errorCode ?? null)) return null
    const newRunId = startRun(sessionId, run.requestSnapshot, runId)
    if (!newRunId) return null
    mutate(sessionId, (current) => ({ ...current, userActionAuditRecords: [...current.userActionAuditRecords, { actionId: globalThis.crypto?.randomUUID?.() ?? `audit-${Date.now()}`, sessionId, runId: newRunId, actionType: 'retry_requested', createdAt: now(), summary: `对运行 ${runId} 发起第 ${run.retryAttempt + 1} 次重试`, result: 'recorded', metadata: { retryOfRunId: runId, retryAttempt: run.retryAttempt + 1 } }] }), true)
    return { runId: newRunId, request: run.requestSnapshot }
  }, [mutate, startRun])

  const recordReview = useCallback((sessionId: string, runId: string, input: { reviewType: ReviewType; decision: ReviewDecision; comment: string; supplementalInformation?: HumanReviewRecord['supplementalInformation']; relatedEvidenceIds?: string[]; relatedRelationIds?: string[] }) => {
    const createdAt = now()
    const reviewId = globalThis.crypto?.randomUUID?.() ?? `review-${Date.now()}`
    mutate(sessionId, (session) => {
      const run = session.runs.find((candidate) => candidate.runId === runId)
      if (!run) return null
      const record: HumanReviewRecord = { reviewId, sessionId, runId, createdAt, updatedAt: createdAt, reviewType: input.reviewType, decision: input.decision, comment: input.comment.trim().slice(0, 2000), supplementalInformation: input.supplementalInformation ?? null, relatedRelationIds: input.relatedRelationIds ?? session.analysis?.relations.map((relation) => relation.relationId) ?? [], relatedEvidenceIds: input.relatedEvidenceIds ?? [], persistenceScope: 'local_browser', backendWriteStatus: 'not_supported', backendReference: null, reviewerLabel: '当前浏览器用户' }
      return { ...session, updatedAt: createdAt, runs: session.runs.map((candidate) => candidate.runId === runId ? { ...candidate, reviewRecordIds: [...candidate.reviewRecordIds, reviewId], userActionHistory: [...candidate.userActionHistory, reviewId] } : candidate), reviewRecords: [...session.reviewRecords, record], userActionAuditRecords: [...session.userActionAuditRecords, { actionId: globalThis.crypto?.randomUUID?.() ?? `audit-${Date.now()}`, sessionId, runId, actionType: input.reviewType === 'information_supplement' ? 'supplement_recorded' : 'review_recorded', createdAt, summary: '已保存本地人工复核记录，尚未写回后端', result: 'recorded', metadata: { reviewType: input.reviewType, decision: input.decision, backendWriteStatus: 'not_supported' } }] }
    }, true)
  }, [mutate])
  const setActiveTab = useCallback((sessionId: string, tab: AnalysisTabId) => mutate(sessionId, (session) => ({ ...session, ui: { ...session.ui, activeTab: tab }, updatedAt: now() })), [mutate])

  const value = useMemo<AnalysisSessionContextValue>(() => ({
    initialized, sessions, corruptedSessions, currentSessionId,
    currentSession: sessions.find((session) => session.sessionId === currentSessionId) ?? null,
    persistenceStatus, persistenceMessage,
    createSession, selectSession, renameSession, deleteSession, clearSessions,
    appendMessages, startRun, markRunAnalyzing, completeRun, completeConversationTurn, failRun, beginCancellation, finishCancellation, retryRun, recordReview, setActiveTab,
  }), [initialized, sessions, corruptedSessions, currentSessionId, persistenceStatus, persistenceMessage, createSession, selectSession, renameSession, deleteSession, clearSessions, appendMessages, startRun, markRunAnalyzing, completeRun, completeConversationTurn, failRun, beginCancellation, finishCancellation, retryRun, recordReview, setActiveTab])

  return <AnalysisSessionContext.Provider value={value}>{children}</AnalysisSessionContext.Provider>
}

// This hook intentionally shares the provider module's private context.
// eslint-disable-next-line react-refresh/only-export-components
export function useAnalysisSessions(): AnalysisSessionContextValue {
  const value = useContext(AnalysisSessionContext)
  if (!value) throw new Error('useAnalysisSessions must be used within AnalysisSessionProvider')
  return value
}
