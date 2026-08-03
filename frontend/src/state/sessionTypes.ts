import type { AnalysisViewModel } from '../types/analysis'
import type { ChatMessage } from '../features/AgentWorkspace/ConversationThread'

export const CURRENT_SESSION_SCHEMA_VERSION = 1
export const SESSION_DATABASE_NAME = 'low-altitude-analysis-sessions'
export const SESSION_OBJECT_STORE = 'sessions'
export const MAX_SESSIONS = 30
export const MAX_RUNS_PER_SESSION = 20

export type SessionDataSource = 'mock' | 'real_fake_backend'
export type AnalysisRunStatus =
  | 'idle'
  | 'submitting'
  | 'analyzing'
  | 'completed'
  | 'waiting_for_human'
  | 'needs_more_information'
  | 'manual_intervention_required'
  | 'failed'
  | 'interrupted'

export type AnalysisTabId = 'overview' | 'requirements' | 'conflicts' | 'evidence' | 'execution'

export interface AnalysisRun {
  runId: string
  status: AnalysisRunStatus
  startedAt: string
  finishedAt: string | null
  errorCode: string | null
  errorMessage: string | null
}

export interface SessionUiState {
  activeTab: AnalysisTabId
}

export interface AnalysisSession {
  schemaVersion: number
  sessionId: string
  title: string
  createdAt: string
  updatedAt: string
  lastOpenedAt: string
  dataSource: SessionDataSource
  messages: ChatMessage[]
  analysis: AnalysisViewModel | null
  runs: AnalysisRun[]
  ui: SessionUiState
}

export interface SessionSummary {
  sessionId: string
  title: string
  updatedAt: string
  dataSource: SessionDataSource
  status: AnalysisRunStatus
  isCorrupted?: boolean
}

export function currentRun(session: AnalysisSession): AnalysisRun | null {
  return session.runs.at(-1) ?? null
}

export function sessionSummary(session: AnalysisSession): SessionSummary {
  return {
    sessionId: session.sessionId,
    title: session.title,
    updatedAt: session.updatedAt,
    dataSource: session.dataSource,
    status: currentRun(session)?.status ?? 'idle',
  }
}
