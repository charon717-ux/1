import type {
  AgentWorkflowRun,
  DataClassification,
  DocumentResponse,
  ExcelImportReport,
  EvaluationReport,
  InterviewSession,
  KnowledgeIndexResponse,
  ProviderStatusResponse,
  RequirementDraft,
} from '../types/api'

const GENERIC_ERROR = '服务暂时不可用，请稍后重试'

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export async function parseApiError(response: Response): Promise<ApiError> {
  try {
    const payload = (await response.json()) as {
      error?: { code?: unknown; message?: unknown }
    }
    const code = typeof payload.error?.code === 'string' ? payload.error.code : `HTTP_${response.status}`
    const message = typeof payload.error?.message === 'string' ? payload.error.message : GENERIC_ERROR
    return new ApiError(code, message, response.status)
  } catch {
    return new ApiError(`HTTP_${response.status}`, GENERIC_ERROR, response.status)
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...init,
      headers: {
        ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...init?.headers,
      },
    })
  } catch {
    throw new ApiError('NETWORK_UNAVAILABLE', '无法连接后端服务，请确认 API 已启动', 0)
  }
  if (!response.ok) throw await parseApiError(response)
  return (await response.json()) as T
}

export const api = {
  getProviderStatus(): Promise<ProviderStatusResponse> {
    return request('/api/providers/status')
  },

  getEvaluationSummary(): Promise<EvaluationReport> {
    return request('/api/evaluations/summary')
  },

  startInterview(initialMessage: string): Promise<InterviewSession> {
    return request('/api/interviews', {
      method: 'POST',
      body: JSON.stringify({
        initial_message: initialMessage,
        data_classification: 'synthetic',
        max_question_rounds: 5,
      }),
    })
  },

  answerInterview(sessionId: string, message: string): Promise<InterviewSession> {
    return request(`/api/interviews/${sessionId}/answers`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    })
  },

  confirmInterview(sessionId: string): Promise<InterviewSession> {
    return request(`/api/interviews/${sessionId}/confirm`, { method: 'POST' })
  },

  editDraft(sessionId: string, changes: Record<string, string | string[]>): Promise<InterviewSession> {
    return request(`/api/interviews/${sessionId}/draft`, {
      method: 'PATCH',
      body: JSON.stringify({ changes }),
    })
  },

  uploadDocument(file: File, classification: DataClassification): Promise<DocumentResponse> {
    const body = new FormData()
    body.append('file', file)
    body.append('data_classification', classification)
    body.append('classification_confirmed', 'true')
    return request('/api/documents/upload', { method: 'POST', body })
  },

  importExcel(file: File, classification: DataClassification): Promise<ExcelImportReport> {
    const body = new FormData()
    body.append('file', file)
    body.append('data_classification', classification)
    body.append('classification_confirmed', 'true')
    return request('/api/imports/excel', { method: 'POST', body })
  },

  indexDemoEvidence(draft: RequirementDraft): Promise<KnowledgeIndexResponse> {
    const capabilities = draft.required_capabilities.map((item) => item.value).join('、')
    return request('/api/knowledge/documents', {
      method: 'POST',
      body: JSON.stringify({
        title: '合成演示证据：巡查能力与人工复核流程',
        content: `合成材料描述 ${capabilities || '影像采集'}、数据处理、平台集成和人工复核流程，仅用于离线 POC 验证。`,
        document_type: 'synthetic_demo_note',
        jurisdiction_id: 'national',
        department_id: null,
        scenario_types: [draft.scenario_type.value, 'general'],
        effective_from: '2026-01-01',
        effective_to: null,
        source_url: null,
        source_level: 'synthetic_demo',
        authority_level: 'non_authoritative',
        data_classification: 'synthetic',
        permission_tags: ['analyst'],
        version: '1.0.0',
      }),
    })
  },

  startAgentRun(requirementId: string): Promise<AgentWorkflowRun> {
    return request('/api/agent-runs', {
      method: 'POST',
      body: JSON.stringify({
        requirement_id: requirementId,
        as_of: new Date().toISOString().slice(0, 10),
        allowed_classifications: ['public', 'synthetic'],
        permission_tags: ['analyst'],
        max_revision_count: 2,
      }),
    })
  },

  confirmAgentRun(runId: string, approved: boolean): Promise<AgentWorkflowRun> {
    return request(`/api/agent-runs/${runId}/confirm`, {
      method: 'POST',
      body: JSON.stringify({
        approved,
        notes: approved ? '人工确认演示输出，仅用于辅助分析' : '人工退回，需补充证据后重新评审',
      }),
    })
  },
}
