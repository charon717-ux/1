import type { ReactNode } from 'react'
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { AnalysisSessionProvider, useAnalysisSessions } from './AnalysisSessionContext'
import { InMemorySessionRepository } from '../persistence/inMemorySessionRepository'
import { adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from '../api/mock/hybridAnalysisMock'
import { analysisRequestRegistry } from '../runtime/analysisRequestRegistry'
import type { AnalysisRequestViewModel } from '../types/analysis'

function makeRequest(): AnalysisRequestViewModel {
  return {
    requirementIds: ['REQ-2026-001', 'REQ-2026-002'],
    enableSemanticAnalysis: true,
    enablePolicyEvidence: true,
    requireHumanConfirmation: true,
    maxLlmCalls: null,
    maxToolCalls: null,
    maxWorkflowSteps: null,
    includeInformationGaps: true,
  }
}

function completedAnalysis() {
  return adaptAnalysisResponse(buildMockAnalysisResponse({ finalStatus: 'completed' }))
}

describe('AnalysisSessionContext — cancellation safety', () => {
  const repo = new InMemorySessionRepository()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <AnalysisSessionProvider repository={repo}>{children}</AnalysisSessionProvider>
  )

  afterEach(() => {
    // Reset persisted sessions between tests so they stay independent.
    void repo.clearSessions()
  })

  it('keeps a cancelled run cancelled when a late response arrives', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionId = ''
    let runId = ''
    act(() => {
      sessionId = result.current.createSession().sessionId
    })
    act(() => {
      runId = result.current.startRun(sessionId, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionId, runId)
    })
    act(() => {
      result.current.beginCancellation(sessionId, runId)
      result.current.finishCancellation(sessionId, runId)
    })
    const cancelled = result.current.sessions.find((s) => s.sessionId === sessionId)?.runs.at(-1)
    expect(cancelled?.status).toBe('cancelled')

    // A late server response must NOT revive or overwrite the cancelled run.
    act(() => {
      result.current.completeRun(sessionId, runId, completedAnalysis(), [])
    })
    const afterLate = result.current.sessions.find((s) => s.sessionId === sessionId)?.runs.at(-1)
    expect(afterLate?.status).toBe('cancelled')
  })

  it('isolates a cancellation to its own session, leaving others untouched', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionA = ''
    let sessionB = ''
    let runA = ''
    let runB = ''
    act(() => {
      sessionA = result.current.createSession().sessionId
      sessionB = result.current.createSession().sessionId
    })
    act(() => {
      runA = result.current.startRun(sessionA, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionA, runA)
      runB = result.current.startRun(sessionB, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionB, runB)
    })
    act(() => {
      result.current.beginCancellation(sessionA, runA)
      result.current.finishCancellation(sessionA, runA)
    })
    const statusA = result.current.sessions.find((s) => s.sessionId === sessionA)?.runs.at(-1)?.status
    const statusB = result.current.sessions.find((s) => s.sessionId === sessionB)?.runs.at(-1)?.status
    expect(statusA).toBe('cancelled')
    expect(statusB).toBe('analyzing')
  })
})

describe('analysis request registry — no controller reuse', () => {
  it('releases a controller after a run ends and never reuses it for a new run', () => {
    const session = 'isolation-session'
    const controller1 = new AbortController()
    const controller2 = new AbortController()
    analysisRequestRegistry.register(session, 'run-1', controller1)
    expect(analysisRequestRegistry.hasActiveRequest(session, 'run-1')).toBe(true)
    analysisRequestRegistry.release(session, 'run-1')
    expect(analysisRequestRegistry.hasActiveRequest(session, 'run-1')).toBe(false)

    analysisRequestRegistry.register(session, 'run-2', controller2)
    expect(analysisRequestRegistry.hasActiveRequest(session, 'run-2')).toBe(true)
    expect(analysisRequestRegistry.hasActiveRequest(session, 'run-1')).toBe(false)
    analysisRequestRegistry.release(session, 'run-2')
  })

  it('aborts only the targeted run, not other active requests', () => {
    const session = 'targeted-session'
    const a = new AbortController()
    const b = new AbortController()
    analysisRequestRegistry.register(session, 'run-a', a)
    analysisRequestRegistry.register(session, 'run-b', b)
    analysisRequestRegistry.abort(session, 'run-a')
    expect(a.signal.aborted).toBe(true)
    expect(b.signal.aborted).toBe(false)
    analysisRequestRegistry.release(session, 'run-a')
    analysisRequestRegistry.release(session, 'run-b')
  })
})

describe('AnalysisSessionContext — re-analysis from review states', () => {
  const repo = new InMemorySessionRepository()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <AnalysisSessionProvider repository={repo}>{children}</AnalysisSessionProvider>
  )

  afterEach(() => {
    void repo.clearSessions()
  })

  function analysisWith(finalStatus: 'needs_more_information' | 'manual_intervention_required', errorCode: string | null = null) {
    const analysis = adaptAnalysisResponse(buildMockAnalysisResponse({ finalStatus }))
    return { ...analysis, errorCode }
  }

  it('re-analyses needs_more_information into a new run linked to the original', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionId = ''
    let runId = ''
    act(() => {
      sessionId = result.current.createSession().sessionId
    })
    act(() => {
      runId = result.current.startRun(sessionId, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionId, runId)
    })
    act(() => {
      result.current.completeRun(sessionId, runId, analysisWith('needs_more_information'), [])
    })
    const original = result.current.sessions.find((s) => s.sessionId === sessionId)?.runs.at(-1)
    expect(original?.status).toBe('needs_more_information')

    let next: { runId: string; request: AnalysisRequestViewModel } | null = null
    act(() => {
      next = result.current.retryRun(sessionId, runId)
    })
    expect(next).not.toBeNull()
    const session = result.current.sessions.find((s) => s.sessionId === sessionId)
    const originalAfter = session?.runs.find((r) => r.runId === runId)
    const newRun = session?.runs.find((r) => r.runId === next?.runId)
    expect(originalAfter?.status).toBe('needs_more_information')
    expect(originalAfter?.retryAttempt).toBe(0)
    expect(newRun?.retryOfRunId).toBe(runId)
    expect(newRun?.retryAttempt).toBe(1)
    expect(newRun?.status).toBe('submitting')
  })

  it('blocks re-execution of a non-retryable (security) manual intervention', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionId = ''
    let runId = ''
    act(() => {
      sessionId = result.current.createSession().sessionId
    })
    act(() => {
      runId = result.current.startRun(sessionId, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionId, runId)
    })
    act(() => {
      result.current.completeRun(sessionId, runId, analysisWith('manual_intervention_required', 'PROMPT_INJECTION_SIGNAL_DETECTED'), [])
    })
    let next: unknown = 'untouched'
    act(() => {
      next = result.current.retryRun(sessionId, runId)
    })
    expect(next).toBeNull()
  })

  it('allows re-execution of a retryable manual intervention and links the new run', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionId = ''
    let runId = ''
    act(() => {
      sessionId = result.current.createSession().sessionId
    })
    act(() => {
      runId = result.current.startRun(sessionId, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionId, runId)
    })
    act(() => {
      result.current.completeRun(sessionId, runId, analysisWith('manual_intervention_required', 'TOOL_EXECUTION_FAILED'), [])
    })
    let next: { runId: string; request: AnalysisRequestViewModel } | null = null
    act(() => {
      next = result.current.retryRun(sessionId, runId)
    })
    expect(next).not.toBeNull()
    const session = result.current.sessions.find((s) => s.sessionId === sessionId)
    expect(session?.runs.find((r) => r.runId === next?.runId)?.retryOfRunId).toBe(runId)
  })

  it('keeps a local review record across a re-analysis without rewriting the run status', () => {
    const { result } = renderHook(() => useAnalysisSessions(), { wrapper })
    let sessionId = ''
    let runId = ''
    act(() => {
      sessionId = result.current.createSession().sessionId
    })
    act(() => {
      runId = result.current.startRun(sessionId, makeRequest()) ?? ''
      result.current.markRunAnalyzing(sessionId, runId)
    })
    act(() => {
      result.current.completeRun(sessionId, runId, analysisWith('needs_more_information'), [])
    })
    act(() => {
      result.current.recordReview(sessionId, runId, {
        reviewType: 'information_supplement',
        decision: 'information_added',
        comment: '补充坐标',
        supplementalInformation: { requirementId: null, fieldName: 'area_description', value: '31.2N', note: '坐标' },
      })
    })
    const recorded = result.current.sessions.find((s) => s.sessionId === sessionId)
    expect(recorded?.reviewRecords).toHaveLength(1)
    expect(recorded?.runs.find((r) => r.runId === runId)?.status).toBe('needs_more_information')

    act(() => {
      result.current.retryRun(sessionId, runId)
    })
    const after = result.current.sessions.find((s) => s.sessionId === sessionId)
    // The review record and the original run are preserved alongside the new run.
    expect(after?.reviewRecords).toHaveLength(1)
    expect(after?.runs.find((r) => r.runId === runId)?.status).toBe('needs_more_information')
  })
})
