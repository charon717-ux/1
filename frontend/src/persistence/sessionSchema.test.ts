import { describe, expect, it } from 'vitest'

import {
  isRecord,
  validateCancellationRecord,
  validateHumanReviewRecord,
  validateReviewRecords,
  validateUserActionAuditRecord,
  validateUserActionRecords,
} from './sessionSchema'

describe('sessionSchema — prototype-pollution-safe object check', () => {
  it('accepts ordinary plain objects', () => {
    expect(isRecord({ a: 1 })).toBe(true)
    expect(isRecord(Object.create(null))).toBe(true)
  })

  it('rejects primitives, arrays, and null', () => {
    expect(isRecord(null)).toBe(false)
    expect(isRecord([])).toBe(false)
    expect(isRecord('x')).toBe(false)
    expect(isRecord(42)).toBe(false)
  })

  it('rejects prototype-pollution keys as own properties', () => {
    const poisoned = {} as Record<string, unknown>
    Object.defineProperty(poisoned, '__proto__', { value: { polluted: true }, configurable: true })
    expect(isRecord(poisoned)).toBe(false)
    const constructed = {} as Record<string, unknown>
    Object.defineProperty(constructed, 'constructor', { value: {}, configurable: true })
    expect(isRecord(constructed)).toBe(false)
  })
})

const validReview = {
  reviewId: 'r1',
  sessionId: 's1',
  runId: 'run-1',
  createdAt: '2026-01-01T00:00:00.000Z',
  updatedAt: '2026-01-01T00:00:00.000Z',
  reviewType: 'confirmation',
  decision: 'confirmed',
  comment: 'ok',
  supplementalInformation: null,
  relatedRelationIds: [],
  relatedEvidenceIds: [],
  persistenceScope: 'local_browser',
  backendWriteStatus: 'not_supported',
  backendReference: null,
  reviewerLabel: 'tester',
}

describe('sessionSchema — HumanReviewRecord validation', () => {
  it('returns a clean record when all fields are valid', () => {
    const result = validateHumanReviewRecord(validReview)
    expect(result.corrupted).toBeUndefined()
    expect(result.reviewId).toBe('r1')
    expect(result.decision).toBe('confirmed')
  })

  it('quarantines a record missing required fields', () => {
    const result = validateHumanReviewRecord({ reviewId: 'bad', sessionId: 's1' })
    expect(result.corrupted).toBe(true)
    expect(result.decision).toBe('unresolved')
  })

  it('quarantines a record with an unknown review type', () => {
    const result = validateHumanReviewRecord({ ...validReview, reviewType: 'bogus' })
    expect(result.corrupted).toBe(true)
  })

  it('quarantines a record with malformed supplemental information', () => {
    const result = validateHumanReviewRecord({
      ...validReview,
      supplementalInformation: { requirementId: null, fieldName: 123, value: 'x', note: 'y' },
    })
    expect(result.corrupted).toBe(true)
  })

  it('rejects non-object payloads without throwing', () => {
    expect(validateHumanReviewRecord('nonsense').corrupted).toBe(true)
    expect(validateHumanReviewRecord(null).corrupted).toBe(true)
  })

  it('validateReviewRecords drops nothing but quarantines bad entries', () => {
    const result = validateReviewRecords([validReview, { reviewId: 'bad' }])
    expect(result).toHaveLength(2)
    expect(result[0].corrupted).toBeUndefined()
    expect(result[1].corrupted).toBe(true)
  })

  it('validateReviewRecords returns an empty array for non-arrays', () => {
    expect(validateReviewRecords({})).toEqual([])
    expect(validateReviewRecords(null)).toEqual([])
  })
})

const validAction = {
  actionId: 'a1',
  sessionId: 's1',
  runId: 'run-1',
  actionType: 'review_recorded',
  createdAt: '2026-01-01T00:00:00.000Z',
  summary: 'recorded',
  result: 'recorded',
  metadata: {},
}

describe('sessionSchema — UserActionAuditRecord validation', () => {
  it('returns a clean record when valid', () => {
    const result = validateUserActionAuditRecord(validAction)
    expect(result.corrupted).toBeUndefined()
    expect(result.actionId).toBe('a1')
  })

  it('quarantines an invalid action record', () => {
    expect(validateUserActionAuditRecord({ actionId: 'bad' }).corrupted).toBe(true)
  })

  it('returns an empty array for non-arrays', () => {
    expect(validateUserActionRecords('x')).toEqual([])
  })
})

describe('sessionSchema — CancellationRecord validation', () => {
  it('returns null for null/undefined', () => {
    expect(validateCancellationRecord(null)).toBeNull()
    expect(validateCancellationRecord(undefined)).toBeNull()
  })

  it('returns a clean record when valid', () => {
    const valid = {
      cancellationId: 'c1',
      sessionId: 's1',
      runId: 'run-1',
      requestedAt: '2026-01-01T00:00:00.000Z',
      acknowledgedAt: null,
      reason: 'user_cancel',
      scope: 'client_request_only',
      clientRequestAborted: true,
      serverCancellationConfirmed: false,
      note: 'cancelled',
    }
    const result = validateCancellationRecord(valid)
    expect(result?.corrupted).toBeUndefined()
    expect(result?.cancellationId).toBe('c1')
  })

  it('quarantines an invalid cancellation', () => {
    const result = validateCancellationRecord({ cancellationId: 'bad' })
    expect(result?.corrupted).toBe(true)
  })
})
