import type { AnalysisSession } from '../state/sessionTypes'

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function assertPersistedSession(value: unknown): asserts value is AnalysisSession {
  if (
    !isRecord(value)
    || typeof value.sessionId !== 'string'
    || typeof value.title !== 'string'
    || typeof value.createdAt !== 'string'
    || typeof value.updatedAt !== 'string'
    || typeof value.lastOpenedAt !== 'string'
  ) {
    throw new Error('Session is missing required fields')
  }
  if (!Array.isArray(value.messages) || !Array.isArray(value.runs) || !isRecord(value.ui)) {
    throw new Error('Session has an invalid persisted shape')
  }
  if (!value.messages.every((message) => isRecord(message) && typeof message.id === 'string' && typeof message.kind === 'string' && typeof message.content === 'string' && typeof message.timestamp === 'string')) {
    throw new Error('Session has invalid persisted messages')
  }
  if (!value.runs.every((run) => isRecord(run) && typeof run.runId === 'string' && typeof run.status === 'string' && typeof run.startedAt === 'string')) {
    throw new Error('Session has invalid persisted runs')
  }
  if (value.analysis !== null) {
    if (!isRecord(value.analysis) || typeof value.analysis.analysisId !== 'string' || typeof value.analysis.finalStatus !== 'string' || !Array.isArray(value.analysis.relations) || !value.analysis.relations.every(isRecord) || !Array.isArray(value.analysis.issues) || !value.analysis.issues.every(isRecord) || !Array.isArray(value.analysis.coordinationSuggestions) || !value.analysis.coordinationSuggestions.every(isRecord) || !Array.isArray(value.analysis.semanticDecisions) || !value.analysis.semanticDecisions.every(isRecord) || !isRecord(value.analysis.dependency) || !Array.isArray(value.analysis.dependency.nodeIds) || !Array.isArray(value.analysis.dependency.edges) || !value.analysis.dependency.edges.every(isRecord) || !Array.isArray(value.analysis.nodeTraces) || !value.analysis.nodeTraces.every(isRecord) || !isRecord(value.analysis.usage)) {
      throw new Error('Session has invalid persisted analysis')
    }
  }
}
