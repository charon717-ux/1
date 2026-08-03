import { describe, expect, it } from 'vitest'

import { InMemorySessionRepository } from './inMemorySessionRepository'
import { SessionPersistenceError } from './persistenceErrors'
import { migratePersistedSession } from './sessionMigrations'
import { createAnalysisSession } from '../state/sessionFactory'

describe('analysis session persistence', () => {
  it('round-trips a session through the in-memory repository', async () => {
    const repository = new InMemorySessionRepository()
    const session = createAnalysisSession('巡查分析')
    await repository.saveSession(session)

    expect((await repository.listSessions())[0]).toMatchObject({ sessionId: session.sessionId, title: '巡查分析' })
    expect(await repository.getSession(session.sessionId)).toMatchObject({ sessionId: session.sessionId, schemaVersion: 1 })
  })

  it('marks an unfinished persisted run as interrupted without retrying it', () => {
    const session = createAnalysisSession()
    session.runs.push({ runId: 'run-1', status: 'analyzing', startedAt: session.createdAt, finishedAt: null, errorCode: null, errorMessage: null })

    const migrated = migratePersistedSession(session)
    expect(migrated.runs[0]).toMatchObject({ status: 'interrupted', errorCode: 'ANALYSIS_INTERRUPTED' })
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
})
