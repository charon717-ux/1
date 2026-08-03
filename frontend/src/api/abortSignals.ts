// Composition of a caller-supplied AbortSignal with an internal request
// timeout signal.
//
// Why this exists: `requestJson` must honour BOTH the caller's cancellation
// (user hitting "stop waiting", a session being deleted, page unload) AND its
// own timeout. Previously the internal timeout controller was only created
// when no caller signal was present, so a caller signal silently disabled the
// timeout — a request could hang forever. We now always run a timeout and
// combine it with the caller signal.
//
// The combined signal records *which* trigger fired first so the error layer
// can tell a user cancellation apart from a timeout (and from a session
// deletion / page-lifecycle abort). The first reason to arrive wins; later
// signals never overwrite the original classification.

export type CancellationCategory =
  | 'user_cancel'
  | 'session_delete'
  | 'page_lifecycle'
  | 'timeout'

export interface CancellationReason {
  category: CancellationCategory
}

export const USER_CANCEL_REASON: CancellationReason = { category: 'user_cancel' }
export const SESSION_DELETE_REASON: CancellationReason = { category: 'session_delete' }
export const PAGE_LIFECYCLE_REASON: CancellationReason = { category: 'page_lifecycle' }
export const TIMEOUT_REASON: CancellationReason = { category: 'timeout' }

const KNOWN_CATEGORIES: ReadonlySet<string> = new Set<CancellationCategory>([
  'user_cancel',
  'session_delete',
  'page_lifecycle',
  'timeout',
])

export function isCancellationReason(value: unknown): value is CancellationReason {
  if (typeof value !== 'object' || value === null) return false
  const category = (value as { category?: unknown }).category
  return typeof category === 'string' && KNOWN_CATEGORIES.has(category)
}

export interface CombinedAbortSignals {
  signal: AbortSignal
  cleanup: () => void
}

export interface CombineAbortSignalsOptions {
  callerSignal?: AbortSignal | null
  timeoutSignal: AbortSignal
}

// Returns a combined signal plus a `cleanup` that MUST be called once the
// request settles (success or failure) so the listener bookkeeping does not
// leak across requests. `cleanup` is safe to call more than once.
export function combineAbortSignals(options: CombineAbortSignalsOptions): CombinedAbortSignals {
  const { callerSignal, timeoutSignal } = options

  if (!callerSignal) {
    return { signal: timeoutSignal, cleanup: () => undefined }
  }

  // Native composition: `AbortSignal.any` propagates the triggering source's
  // `reason` onto the returned signal, so classification stays accurate.
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.any === 'function') {
    return { signal: AbortSignal.any([callerSignal, timeoutSignal]), cleanup: () => undefined }
  }

  // Manual fallback with first-reason-wins semantics and explicit cleanup.
  const controller = new AbortController()
  let settled = false
  let cleanup: (() => void) | null = null

  const settle = (source: 'caller' | 'timeout') => {
    if (settled) return
    settled = true
    const reason: CancellationReason =
      source === 'timeout'
        ? TIMEOUT_REASON
        : isCancellationReason(callerSignal.reason)
          ? (callerSignal.reason as CancellationReason)
          : USER_CANCEL_REASON
    controller.abort(reason)
  }

  const onCallerAbort = () => settle('caller')
  const onTimeoutAbort = () => settle('timeout')
  callerSignal.addEventListener('abort', onCallerAbort)
  timeoutSignal.addEventListener('abort', onTimeoutAbort)

  cleanup = () => {
    callerSignal.removeEventListener('abort', onCallerAbort)
    timeoutSignal.removeEventListener('abort', onTimeoutAbort)
  }

  return {
    signal: controller.signal,
    cleanup: () => {
      cleanup?.()
      cleanup = null
    },
  }
}

// Maps an abort `reason` (whatever the signal carries) to a stable category.
// An unrecognized reason is treated as a client-initiated cancellation — never
// as a network error and never as a timeout.
export function classifyAbortReason(reason: unknown): CancellationCategory {
  if (isCancellationReason(reason)) return reason.category
  return 'user_cancel'
}
