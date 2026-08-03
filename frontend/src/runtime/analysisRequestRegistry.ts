import { SESSION_DELETE_REASON, USER_CANCEL_REASON, PAGE_LIFECYCLE_REASON, type CancellationReason } from '../api/abortSignals'

function key(sessionId: string, runId: string): string {
  return `${sessionId}:${runId}`
}

export class AnalysisRequestRegistry {
  private readonly controllers = new Map<string, AbortController>()

  register(sessionId: string, runId: string, controller: AbortController): void {
    const requestKey = key(sessionId, runId)
    if (this.controllers.has(requestKey)) throw new Error(`Active request already exists for ${requestKey}`)
    this.controllers.set(requestKey, controller)
  }

  // Aborts the in-flight request for one run. The reason is forwarded to the
  // controller so the request layer can classify the cancellation (e.g. a user
  // "stop waiting" vs. a session deletion) instead of guessing.
  abort(sessionId: string, runId: string, reason: CancellationReason = USER_CANCEL_REASON): boolean {
    const controller = this.controllers.get(key(sessionId, runId))
    if (!controller) return false
    controller.abort(reason)
    return true
  }

  release(sessionId: string, runId: string): void {
    this.controllers.delete(key(sessionId, runId))
  }

  hasActiveRequest(sessionId: string, runId: string): boolean {
    return this.controllers.has(key(sessionId, runId))
  }

  abortAllForSession(sessionId: string, reason: CancellationReason = SESSION_DELETE_REASON): void {
    for (const [requestKey, controller] of this.controllers) {
      if (requestKey.startsWith(`${sessionId}:`)) controller.abort(reason)
    }
  }

  abortAll(reason: CancellationReason = PAGE_LIFECYCLE_REASON): void {
    for (const controller of this.controllers.values()) controller.abort(reason)
  }
}

export const analysisRequestRegistry = new AnalysisRequestRegistry()
