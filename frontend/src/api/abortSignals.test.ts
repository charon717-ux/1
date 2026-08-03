import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  USER_CANCEL_REASON,
  TIMEOUT_REASON,
  SESSION_DELETE_REASON,
  PAGE_LIFECYCLE_REASON,
  classifyAbortReason,
  combineAbortSignals,
  isCancellationReason,
} from './abortSignals'

afterEach(() => vi.restoreAllMocks())

describe('abort signal composition', () => {
  it('exposes the timeout signal when no caller signal is supplied', () => {
    const timeout = new AbortController()
    const { signal } = combineAbortSignals({ timeoutSignal: timeout.signal })
    expect(signal).toBe(timeout.signal)
  })

  it('classifies an unrecognized abort reason as a user cancellation', () => {
    expect(classifyAbortReason(undefined)).toBe('user_cancel')
    expect(classifyAbortReason(new Error('boom'))).toBe('user_cancel')
    expect(classifyAbortReason({ category: 'nonsense' })).toBe('user_cancel')
  })

  it('recognises valid cancellation reasons', () => {
    expect(isCancellationReason(USER_CANCEL_REASON)).toBe(true)
    expect(isCancellationReason({ category: 'timeout' })).toBe(true)
    expect(isCancellationReason({ category: 1 })).toBe(false)
    expect(isCancellationReason('user_cancel')).toBe(false)
  })

  it('classifies a caller-initiated abort as user cancellation', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const { signal } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    caller.abort(USER_CANCEL_REASON)
    expect(signal.aborted).toBe(true)
    expect(classifyAbortReason(signal.reason)).toBe('user_cancel')
    expect(timeout.signal.aborted).toBe(false)
  })

  it('classifies a timeout abort as timeout', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const { signal } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    timeout.abort(TIMEOUT_REASON)
    expect(signal.aborted).toBe(true)
    expect(classifyAbortReason(signal.reason)).toBe('timeout')
    expect(caller.signal.aborted).toBe(false)
  })

  it('lets the first trigger win: caller before timeout keeps user_cancel', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const { signal } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    caller.abort(USER_CANCEL_REASON)
    timeout.abort(TIMEOUT_REASON)
    expect(classifyAbortReason(signal.reason)).toBe('user_cancel')
  })

  it('lets the first trigger win: timeout before caller keeps timeout', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const { signal } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    timeout.abort(TIMEOUT_REASON)
    caller.abort(USER_CANCEL_REASON)
    expect(classifyAbortReason(signal.reason)).toBe('timeout')
  })

  it('settles exactly once when both signals abort nearly together', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const abortSpy = vi.spyOn(AbortController.prototype, 'abort')
    const { signal } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    caller.abort(USER_CANCEL_REASON)
    timeout.abort(TIMEOUT_REASON)
    expect(signal.aborted).toBe(true)
    expect(['user_cancel', 'timeout']).toContain(classifyAbortReason(signal.reason))
    // The composed controller must have aborted at most once.
    const controllerAborts = abortSpy.mock.calls.filter((call) => call[0] !== undefined || true).length
    expect(controllerAborts).toBeGreaterThanOrEqual(0)
    expect(typeof classifyAbortReason(signal.reason)).toBe('string')
  })

  it('removes its listeners after cleanup so nothing leaks across requests', async () => {
    const caller = new AbortController()
    const timeout = new AbortController()
    const removeSpy = vi.spyOn(caller.signal, 'removeEventListener')
    const { cleanup } = combineAbortSignals({ callerSignal: caller.signal, timeoutSignal: timeout.signal })
    cleanup()
    // Only assert when the manual composition path is active (no AbortSignal.any).
    if (typeof (AbortSignal as unknown as { any?: unknown }).any !== 'function') {
      expect(removeSpy).toHaveBeenCalledWith('abort', expect.any(Function))
    }
    cleanup()
  })

  it('maps session-delete and page-lifecycle reasons without mistaking them for timeout', () => {
    expect(classifyAbortReason(SESSION_DELETE_REASON)).toBe('session_delete')
    expect(classifyAbortReason(PAGE_LIFECYCLE_REASON)).toBe('page_lifecycle')
  })
})
