import type { AnalysisSession, SessionSummary } from '../state/sessionTypes'

export interface AnalysisSessionRepository {
  listSessions(): Promise<SessionSummary[]>
  getSession(sessionId: string): Promise<AnalysisSession | null>
  saveSession(session: AnalysisSession): Promise<void>
  deleteSession(sessionId: string): Promise<void>
  clearSessions(): Promise<void>
}
