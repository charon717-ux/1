import type {
  AnalysisSession,
  CancellationRecord,
  HumanReviewRecord,
  ReviewDecision,
  ReviewType,
  UserActionAuditRecord,
} from '../state/sessionTypes'

const PROTOTYPE_POLLUTION_KEYS = ['__proto__', 'constructor', 'prototype']

/**
 * Prototype-pollution-safe plain-object check. Rejects values that carry
 * pollution keys (`__proto__` / `constructor` / `prototype`) as own
 * properties, and rejects arrays / null / primitives. This is the single
 * gate every persisted value must pass before any field is read.
 */
export function isRecord(value: unknown): value is Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
  return !PROTOTYPE_POLLUTION_KEYS.some((key) => Object.prototype.hasOwnProperty.call(value, key))
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

const REVIEW_TYPES = new Set<ReviewType>([
  'confirmation',
  'information_supplement',
  'manual_intervention',
  'evidence_review',
  'relation_review',
])

const REVIEW_DECISIONS = new Set<ReviewDecision>([
  'confirmed',
  'rejected',
  'returned_for_revision',
  'deferred',
  'information_added',
  'unresolved',
])

const ACTION_TYPES = new Set<UserActionAuditRecord['actionType']>([
  'retry_requested',
  'cancellation_requested',
  'cancellation_completed',
  'review_recorded',
  'supplement_recorded',
])

function asReviewType(value: unknown): ReviewType | null {
  return REVIEW_TYPES.has(value as ReviewType) ? (value as ReviewType) : null
}

function asReviewDecision(value: unknown): ReviewDecision | null {
  return REVIEW_DECISIONS.has(value as ReviewDecision) ? (value as ReviewDecision) : null
}

function asActionType(value: unknown): UserActionAuditRecord['actionType'] | null {
  return ACTION_TYPES.has(value as UserActionAuditRecord['actionType']) ? (value as UserActionAuditRecord['actionType']) : null
}

const QUARANTINE_TIMESTAMP = new Date(0).toISOString()

function quarantineHumanReviewRecord(raw: unknown): HumanReviewRecord {
  const safe = isRecord(raw) ? raw : {}
  return {
    reviewId: typeof safe.reviewId === 'string' ? safe.reviewId : 'quarantined-review-record',
    sessionId: typeof safe.sessionId === 'string' ? safe.sessionId : 'unknown',
    runId: typeof safe.runId === 'string' ? safe.runId : 'unknown',
    createdAt: typeof safe.createdAt === 'string' ? safe.createdAt : QUARANTINE_TIMESTAMP,
    updatedAt: typeof safe.updatedAt === 'string' ? safe.updatedAt : QUARANTINE_TIMESTAMP,
    reviewType: 'confirmation',
    decision: 'unresolved',
    comment: '该复核记录已损坏，无法读取详细内容，已隔离。',
    supplementalInformation: null,
    relatedRelationIds: [],
    relatedEvidenceIds: [],
    persistenceScope: 'local_browser',
    backendWriteStatus: 'not_supported',
    backendReference: null,
    reviewerLabel: 'unknown',
    corrupted: true,
  }
}

/**
 * Strict-but-lightweight validation of a single persisted HumanReviewRecord.
 * Returns the original record when valid, otherwise a quarantined placeholder
 * marked `corrupted`. Never throws — a single bad record must not abort the
 * whole session load.
 */
export function validateHumanReviewRecord(raw: unknown): HumanReviewRecord {
  if (!isRecord(raw)) return quarantineHumanReviewRecord(raw)
  if (
    typeof raw.reviewId !== 'string'
    || typeof raw.sessionId !== 'string'
    || typeof raw.runId !== 'string'
    || typeof raw.createdAt !== 'string'
    || typeof raw.updatedAt !== 'string'
    || asReviewType(raw.reviewType) === null
    || asReviewDecision(raw.decision) === null
    || typeof raw.comment !== 'string'
    || (raw.supplementalInformation !== null && !isRecord(raw.supplementalInformation))
    || !isStringArray(raw.relatedRelationIds)
    || !isStringArray(raw.relatedEvidenceIds)
    || raw.persistenceScope !== 'local_browser'
    || raw.backendWriteStatus !== 'not_supported'
    || raw.backendReference !== null
    || typeof raw.reviewerLabel !== 'string'
  ) {
    return quarantineHumanReviewRecord(raw)
  }
  if (raw.supplementalInformation !== null) {
    const info = raw.supplementalInformation
    if (
      (info.requirementId !== null && typeof info.requirementId !== 'string')
      || typeof info.fieldName !== 'string'
      || typeof info.value !== 'string'
      || typeof info.note !== 'string'
    ) {
      return quarantineHumanReviewRecord(raw)
    }
  }
  return {
    reviewId: raw.reviewId,
    sessionId: raw.sessionId,
    runId: raw.runId,
    createdAt: raw.createdAt,
    updatedAt: raw.updatedAt,
    reviewType: asReviewType(raw.reviewType) as ReviewType,
    decision: asReviewDecision(raw.decision) as ReviewDecision,
    comment: raw.comment,
    supplementalInformation: raw.supplementalInformation as HumanReviewRecord['supplementalInformation'],
    relatedRelationIds: raw.relatedRelationIds,
    relatedEvidenceIds: raw.relatedEvidenceIds,
    persistenceScope: raw.persistenceScope,
    backendWriteStatus: raw.backendWriteStatus,
    backendReference: raw.backendReference,
    reviewerLabel: raw.reviewerLabel,
  }
}

export function validateReviewRecords(raw: unknown): HumanReviewRecord[] {
  if (!Array.isArray(raw)) return []
  return raw.map((record) => validateHumanReviewRecord(record))
}

function quarantineUserActionRecord(raw: unknown): UserActionAuditRecord {
  const safe = isRecord(raw) ? raw : {}
  return {
    actionId: typeof safe.actionId === 'string' ? safe.actionId : 'quarantined-action-record',
    sessionId: typeof safe.sessionId === 'string' ? safe.sessionId : 'unknown',
    runId: typeof safe.runId === 'string' ? safe.runId : 'unknown',
    actionType: 'review_recorded',
    createdAt: typeof safe.createdAt === 'string' ? safe.createdAt : QUARANTINE_TIMESTAMP,
    summary: '该操作审计记录已损坏，无法读取详细内容，已隔离。',
    result: 'recorded',
    metadata: {},
    corrupted: true,
  }
}

export function validateUserActionAuditRecord(raw: unknown): UserActionAuditRecord {
  if (!isRecord(raw)) return quarantineUserActionRecord(raw)
  if (
    typeof raw.actionId !== 'string'
    || typeof raw.sessionId !== 'string'
    || (raw.runId !== null && typeof raw.runId !== 'string')
    || asActionType(raw.actionType) === null
    || typeof raw.createdAt !== 'string'
    || typeof raw.summary !== 'string'
    || (raw.result !== 'recorded' && raw.result !== 'completed')
    || !isRecord(raw.metadata)
  ) {
    return quarantineUserActionRecord(raw)
  }
  return {
    actionId: raw.actionId,
    sessionId: raw.sessionId,
    runId: raw.runId,
    actionType: asActionType(raw.actionType) as UserActionAuditRecord['actionType'],
    createdAt: raw.createdAt,
    summary: raw.summary,
    result: raw.result,
    metadata: raw.metadata as Record<string, string | number | boolean | null>,
    corrupted: undefined,
  }
}

export function validateUserActionRecords(raw: unknown): UserActionAuditRecord[] {
  if (!Array.isArray(raw)) return []
  return raw.map((record) => validateUserActionAuditRecord(record))
}

function quarantineCancellation(raw: unknown): CancellationRecord {
  const safe = isRecord(raw) ? raw : {}
  return {
    cancellationId: typeof safe.cancellationId === 'string' ? safe.cancellationId : 'quarantined-cancellation',
    sessionId: typeof safe.sessionId === 'string' ? safe.sessionId : 'unknown',
    runId: typeof safe.runId === 'string' ? safe.runId : 'unknown',
    requestedAt: typeof safe.requestedAt === 'string' ? safe.requestedAt : QUARANTINE_TIMESTAMP,
    acknowledgedAt: null,
    reason: typeof safe.reason === 'string' ? safe.reason : 'unknown',
    scope: 'client_request_only',
    clientRequestAborted: false,
    serverCancellationConfirmed: false,
    note: '该取消记录已损坏，已隔离。',
    corrupted: true,
  }
}

export function validateCancellationRecord(raw: unknown): CancellationRecord | null {
  if (raw === null || raw === undefined) return null
  if (!isRecord(raw)) return quarantineCancellation(raw)
  if (
    typeof raw.cancellationId !== 'string'
    || typeof raw.sessionId !== 'string'
    || typeof raw.runId !== 'string'
    || typeof raw.requestedAt !== 'string'
    || (raw.acknowledgedAt !== null && typeof raw.acknowledgedAt !== 'string')
    || typeof raw.reason !== 'string'
    || raw.scope !== 'client_request_only'
    || typeof raw.clientRequestAborted !== 'boolean'
    || typeof raw.serverCancellationConfirmed !== 'boolean'
    || typeof raw.note !== 'string'
  ) {
    return quarantineCancellation(raw)
  }
  return {
    cancellationId: raw.cancellationId,
    sessionId: raw.sessionId,
    runId: raw.runId,
    requestedAt: raw.requestedAt,
    acknowledgedAt: raw.acknowledgedAt,
    reason: raw.reason,
    scope: raw.scope,
    clientRequestAborted: raw.clientRequestAborted,
    serverCancellationConfirmed: raw.serverCancellationConfirmed,
    note: raw.note,
    corrupted: undefined,
  }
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
  if (value.schemaVersion === 2 && (!Array.isArray(value.reviewRecords) || !Array.isArray(value.userActionAuditRecords))) {
    throw new Error('Session v2 is missing local review records')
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
