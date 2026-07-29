import { useCallback, useState } from 'react'

import { api, ApiError } from '../lib/api'
import type { AgentWorkflowRun, InterviewSession, KnowledgeIndexResponse } from '../types/api'

type Operation =
  | 'start-interview'
  | 'answer-interview'
  | 'confirm-requirement'
  | 'index-evidence'
  | 'run-agents'
  | 'confirm-run'

export interface WorkspaceError {
  code: string
  message: string
}

function toWorkspaceError(error: unknown): WorkspaceError {
  if (error instanceof ApiError) return { code: error.code, message: error.message }
  return { code: 'UNEXPECTED_CLIENT_ERROR', message: '页面处理失败，请刷新后重试' }
}

export function useDemoWorkspace() {
  const [session, setSession] = useState<InterviewSession | null>(null)
  const [run, setRun] = useState<AgentWorkflowRun | null>(null)
  const [evidenceIndex, setEvidenceIndex] = useState<KnowledgeIndexResponse | null>(null)
  const [operation, setOperation] = useState<Operation | null>(null)
  const [error, setError] = useState<WorkspaceError | null>(null)

  const execute = useCallback(async <T,>(name: Operation, task: () => Promise<T>): Promise<T | null> => {
    setOperation(name)
    setError(null)
    try {
      return await task()
    } catch (caught) {
      setError(toWorkspaceError(caught))
      return null
    } finally {
      setOperation(null)
    }
  }, [])

  const startInterview = useCallback(
    async (message: string) => {
      const result = await execute('start-interview', () => api.startInterview(message))
      if (result) {
        setSession(result)
        setRun(null)
        setEvidenceIndex(null)
        return true
      }
      return false
    },
    [execute],
  )

  const answerInterview = useCallback(
    async (message: string) => {
      if (!session) return false
      const result = await execute('answer-interview', () =>
        api.answerInterview(session.session_id, message),
      )
      if (result) {
        setSession(result)
        return true
      }
      return false
    },
    [execute, session],
  )

  const confirmRequirement = useCallback(async () => {
    if (!session) return
    const result = await execute('confirm-requirement', () => api.confirmInterview(session.session_id))
    if (result) setSession(result)
  }, [execute, session])

  const indexDemoEvidence = useCallback(async () => {
    if (!session) return
    const result = await execute('index-evidence', () => api.indexDemoEvidence(session.draft))
    if (result) setEvidenceIndex(result)
  }, [execute, session])

  const runAgents = useCallback(async () => {
    if (!session) return
    const result = await execute('run-agents', () => api.startAgentRun(session.draft.id))
    if (result) setRun(result)
  }, [execute, session])

  const confirmRun = useCallback(
    async (approved: boolean) => {
      if (!run) return
      const result = await execute('confirm-run', () => api.confirmAgentRun(run.run_id, approved))
      if (result) setRun(result)
    },
    [execute, run],
  )

  return {
    session,
    run,
    evidenceIndex,
    operation,
    error,
    clearError: () => setError(null),
    startInterview,
    answerInterview,
    confirmRequirement,
    indexDemoEvidence,
    runAgents,
    confirmRun,
  }
}
