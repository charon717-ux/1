import { describe, expect, it } from 'vitest'

import { InMemorySessionRepository } from './inMemorySessionRepository'
import { SessionPersistenceError } from './persistenceErrors'
import { migratePersistedSession } from './sessionMigrations'
import { isRecord } from './sessionSchema'
import { createAnalysisSession } from '../state/sessionFactory'

describe('analysis session persistence', () => {
  it('round-trips a session through the in-memory repository', async () => {
    const repository = new InMemorySessionRepository()
    const session = createAnalysisSession('巡查分析')
    await repository.saveSession(session)

    expect((await repository.listSessions())[0]).toMatchObject({ sessionId: session.sessionId, title: '巡查分析' })
    expect(await repository.getSession(session.sessionId)).toMatchObject({ sessionId: session.sessionId, schemaVersion: 2 })
  })

  it('marks an unfinished persisted run as interrupted without retrying it', () => {
    const session = createAnalysisSession()
    session.runs.push({ runId: 'run-1', status: 'analyzing', startedAt: session.createdAt, finishedAt: null, errorCode: null, errorMessage: null, errorSnapshot: null, requestSnapshot: null, retryOfRunId: null, retryAttempt: 0, cancellation: null, reviewRecordIds: [], userActionHistory: [] })

    const migrated = migratePersistedSession(session)
    expect(migrated.runs[0]).toMatchObject({ status: 'interrupted', errorCode: 'ANALYSIS_INTERRUPTED' })
  })

  it('migrates a v1 session to v2 with empty local review collections', () => {
    const session = createAnalysisSession()
    const v1 = Object.fromEntries(Object.entries(session).filter(([key]) => key !== 'reviewRecords' && key !== 'userActionAuditRecords'))
    const migrated = migratePersistedSession({ ...v1, schemaVersion: 1 })
    expect(migrated).toMatchObject({ schemaVersion: 2, reviewRecords: [], userActionAuditRecords: [] })
  })

  it('rejects a future schema version instead of treating it as valid analysis data', () => {
    const session = createAnalysisSession()
    expect(() => migratePersistedSession({ ...session, schemaVersion: 99 })).toThrow(SessionPersistenceError)
  })

  it('rejects a partial persisted analysis before a results tab can render it', () => {
    const session = createAnalysisSession()
    expect(() => migratePersistedSession({ ...session, analysis: {} })).toThrow(SessionPersistenceError)
  })

  it('rejects malformed analysis collection entries before tab rendering', () => {
    const session = createAnalysisSession()
    session.analysis = {
      analysisId: 'analysis-1', analyzedAt: session.createdAt, requirementIds: [], requirementCount: 0, finalStatus: 'completed', errorCode: null,
      requiresHumanConfirmation: false, semanticAnalysisEnabled: false, revisionCount: 0, relations: [null as never], issues: [],
      dependency: { nodeIds: [], edges: [], topologicalOrder: [], cycles: [], unorderedReason: null }, coordinationSuggestions: [], semanticDecisions: [], evidenceReview: null, nodeTraces: [],
      usage: { workflowStepsUsed: 0, llmCallsUsed: 0, toolCallsUsed: 0, promptTokens: null, completionTokens: null, totalTokens: null, latencyMs: 0, estimatedCost: null, costCurrency: null, costIsEstimate: false }, notes: null, engineVersions: null, promptVersion: null,
    }
    expect(() => migratePersistedSession(session)).toThrow(SessionPersistenceError)
  })

  it('deletes and clears sessions independently', async () => {
    const repository = new InMemorySessionRepository()
    const first = createAnalysisSession('第一个')
    const second = createAnalysisSession('第二个')
    await repository.saveSession(first)
    await repository.saveSession(second)
    await repository.deleteSession(first.sessionId)
    expect(await repository.getSession(first.sessionId)).toBeNull()
    expect(await repository.getSession(second.sessionId)).not.toBeNull()
    await repository.clearSessions()
    expect(await repository.listSessions()).toEqual([])
  })

  it('isolates a corrupted HumanReviewRecord instead of crashing the load', () => {
    const session = createAnalysisSession()
    session.reviewRecords.push({ reviewId: 'bad', sessionId: session.sessionId, runId: 'run-1' } as never)
    const migrated = migratePersistedSession(session)
    expect(migrated.reviewRecords).toHaveLength(1)
    expect(migrated.reviewRecords[0].corrupted).toBe(true)
  })

  it('isolates a corrupted UserActionAuditRecord instead of crashing the load', () => {
    const session = createAnalysisSession()
    session.userActionAuditRecords.push({ actionId: 'bad', sessionId: session.sessionId } as never)
    const migrated = migratePersistedSession(session)
    expect(migrated.userActionAuditRecords).toHaveLength(1)
    expect(migrated.userActionAuditRecords[0].corrupted).toBe(true)
  })

  it('keeps valid review records unmarked and usable after migration', () => {
    const session = createAnalysisSession()
    session.reviewRecords.push({
      reviewId: 'r1', sessionId: session.sessionId, runId: 'run-1',
      createdAt: session.createdAt, updatedAt: session.createdAt,
      reviewType: 'confirmation', decision: 'confirmed', comment: 'ok',
      supplementalInformation: null, relatedRelationIds: [], relatedEvidenceIds: [],
      persistenceScope: 'local_browser', backendWriteStatus: 'not_supported',
      backendReference: null, reviewerLabel: 'tester',
    })
    const migrated = migratePersistedSession(session)
    expect(migrated.reviewRecords).toHaveLength(1)
    expect(migrated.reviewRecords[0].corrupted).toBeUndefined()
    expect(migrated.reviewRecords[0].decision).toBe('confirmed')
  })

  it('rejects prototype-pollution payloads as corrupted, not as valid data', () => {
    const session = createAnalysisSession()
    const poisoned = { ...session }
    Object.defineProperty(poisoned, '__proto__', { value: { polluted: true }, configurable: true })
    expect(isRecord(poisoned)).toBe(false)
    expect(() => migratePersistedSession(poisoned)).toThrow(SessionPersistenceError)
  })

  it('rejects an unknown future schemaVersion before any field access', () => {
    const session = createAnalysisSession()
    expect(() => migratePersistedSession({ ...session, schemaVersion: 99 })).toThrow(SessionPersistenceError)
  })
})
