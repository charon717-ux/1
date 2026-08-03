import type { AnalysisSessionRepository } from './analysisSessionRepository'
import { migratePersistedSession } from './sessionMigrations'
import { sessionSummary, type AnalysisSession, type SessionSummary } from '../state/sessionTypes'

export class InMemorySessionRepository implements AnalysisSessionRepository {
  private readonly sessions = new Map<string, AnalysisSession>()

  async listSessions(): Promise<SessionSummary[]> {
    return [...this.sessions.values()].map(sessionSummary).sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
  }

  async getSession(sessionId: string): Promise<AnalysisSession | null> {
    const value = this.sessions.get(sessionId)
    return value ? structuredClone(value) : null
  }

  async saveSession(session: AnalysisSession): Promise<void> {
    this.sessions.set(session.sessionId, structuredClone(migratePersistedSession(session)))
  }

  async deleteSession(sessionId: string): Promise<void> { this.sessions.delete(sessionId) }
  async clearSessions(): Promise<void> { this.sessions.clear() }
}
