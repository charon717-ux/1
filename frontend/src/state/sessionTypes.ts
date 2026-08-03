import type { AnalysisRequestViewModel, AnalysisViewModel } from '../types/analysis'
import type { ChatMessage } from '../features/AgentWorkspace/ConversationThread'

export const CURRENT_SESSION_SCHEMA_VERSION = 2
export const SESSION_DATABASE_NAME = 'low-altitude-analysis-sessions'
export const SESSION_OBJECT_STORE = 'sessions'
export const MAX_SESSIONS = 30
export const MAX_RUNS_PER_SESSION = 20

export type SessionDataSource = 'mock' | 'real_fake_backend'
export type AnalysisRunStatus =
  | 'idle'
  | 'submitting'
  | 'analyzing'
  | 'cancelling'
  | 'cancelled'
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
  errorSnapshot: ErrorSnapshot | null
  requestSnapshot: AnalysisRequestViewModel | null
  retryOfRunId: string | null
  retryAttempt: number
  cancellation: CancellationRecord | null
  reviewRecordIds: string[]
  userActionHistory: string[]
}

export type RunErrorKind =
  | 'network'
  | 'timeout'
  | 'api_business'
  | 'contract_mismatch'
  | 'validation'
  | 'authorization'
  | 'forbidden'
  | 'not_found'
  | 'server'
  | 'aborted_by_user'
  | 'interrupted'
  | 'persistence'
  | 'unknown'

export interface ErrorSnapshot {
  kind: RunErrorKind
  code: string
  safeMessage: string
  httpStatus: number | null
  occurredAt: string
  retryable: boolean
  detailsAvailable: boolean
  requestId: string | null
  validationIssues: string[]
}

export interface CancellationRecord {
  cancellationId: string
  sessionId: string
  runId: string
  requestedAt: string
  acknowledgedAt: string | null
  reason: string
  scope: 'client_request_only'
  clientRequestAborted: boolean
  serverCancellationConfirmed: boolean
  note: string
  /** Set when the persisted record failed runtime validation; the record is
   *  isolated (kept so the session still loads) but rendered as corrupted. */
  corrupted?: boolean
}

export type ReviewType = 'confirmation' | 'information_supplement' | 'manual_intervention' | 'evidence_review' | 'relation_review'
export type ReviewDecision = 'confirmed' | 'rejected' | 'returned_for_revision' | 'deferred' | 'information_added' | 'unresolved'
export type BackendWriteStatus = 'not_supported' | 'not_attempted' | 'pending' | 'succeeded' | 'failed'

export interface SupplementalInformation {
  requirementId: string | null
  fieldName: string
  value: string
  note: string
}

export interface HumanReviewRecord {
  reviewId: string
  sessionId: string
  runId: string
  createdAt: string
  updatedAt: string
  reviewType: ReviewType
  decision: ReviewDecision
  comment: string
  supplementalInformation: SupplementalInformation | null
  relatedRelationIds: string[]
  relatedEvidenceIds: string[]
  persistenceScope: 'local_browser'
  backendWriteStatus: 'not_supported'
  backendReference: null
  reviewerLabel: string
  /** Set when the persisted record failed runtime validation; the record is
   *  isolated (kept so the session still loads) but rendered as corrupted. */
  corrupted?: boolean
}

export interface UserActionAuditRecord {
  actionId: string
  sessionId: string
  runId: string | null
  actionType: 'retry_requested' | 'cancellation_requested' | 'cancellation_completed' | 'review_recorded' | 'supplement_recorded'
  createdAt: string
  summary: string
  result: 'recorded' | 'completed'
  metadata: Record<string, string | number | boolean | null>
  /** Set when the persisted record failed runtime validation; the record is
   *  isolated (kept so the session still loads) but rendered as corrupted. */
  corrupted?: boolean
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
  reviewRecords: HumanReviewRecord[]
  userActionAuditRecords: UserActionAuditRecord[]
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
