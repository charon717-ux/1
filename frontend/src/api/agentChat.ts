import { adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from './mock/hybridAnalysisMock'
import { adaptPipelineResult, type PipelineRunResult, type PipelineRunResultDTO } from './pipeline'
import { apiBaseUrl, apiMode, delay, requestJson } from './client'
import { ApiClientError } from './errors'

export type AgentAction = 'analyze' | 'reanalyze' | 'answer' | 'search_policy' | 'search_web' | 'clarify'

export interface AgentHistoryMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface AgentTurnRequest {
  conversationId: string
  message: string
  history: AgentHistoryMessage[]
  analysisSummary: string | null
}

export interface AgentTurnEvent {
  kind: 'planning' | 'tool' | 'analysis' | 'answer'
  label: string
  detail: string | null
  status: 'running' | 'completed' | 'skipped' | 'failed'
  toolName: string | null
}

interface AgentStreamErrorPayload {
  code: string
  message: string
  error_type?: string
  detail?: string
}

export interface AgentCitation {
  sourceKind: 'policy_library' | 'public_web'
  title: string
  excerpt: string
  sourceUrl: string | null
  jurisdictionId: string | null
  documentId: string | null
  policyId: string | null
  issuer: string | null
  documentNumber: string | null
  locator: string | null
  supportStatus: string
}

export interface AgentTurnResult {
  conversationId: string
  action: AgentAction
  answer: string
  events: AgentTurnEvent[]
  citations: AgentCitation[]
  pipeline: PipelineRunResult | null
}

export type AgentTurnStreamEvent = AgentTurnEvent

interface AgentTurnResponseDTO {
  conversation_id: string
  action: AgentAction
  answer: string
  events: Array<{
    kind: AgentTurnEvent['kind']
    label: string
    detail: string | null
    status: AgentTurnEvent['status']
    tool_name: string | null
  }>
  citations: Array<{
    source_kind: AgentCitation['sourceKind']
    title: string
    excerpt: string
    source_url: string | null
    jurisdiction_id: string | null
    document_id: string | null
    policy_id: string | null
    issuer: string | null
    document_number: string | null
    locator: string | null
    support_status: string
  }>
  pipeline: PipelineRunResultDTO | null
}

export async function sendAgentTurn(
  request: AgentTurnRequest,
  options?: { signal?: AbortSignal; timeoutMs?: number },
): Promise<AgentTurnResult> {
  if (apiMode === 'mock') {
    await delay(250, options?.signal)
    const analysis = adaptAnalysisResponse(buildMockAnalysisResponse())
    return {
      conversationId: request.conversationId,
      action: request.analysisSummary ? 'answer' : 'analyze',
      answer: request.analysisSummary
        ? '这是模拟 Agent 基于当前会话形成的答复；连接真实后端后会由模型判断是否调用 RAG 或联网工具。'
        : '模拟 Agent 已完成需求分析。你可以继续追问政策依据、风险变化或补充任务条件。',
      events: [
        { kind: 'planning', label: '判断任务意图', detail: '模拟环境中的确定性规划。', status: 'completed', toolName: null },
        { kind: 'analysis', label: '完成需求分析', detail: '结果来自合成演示数据。', status: 'completed', toolName: 'mock_hybrid_analysis' },
      ],
      citations: [],
      pipeline: request.analysisSummary ? null : {
        pipelineId: `mock-${Date.now()}`,
        createdAt: new Date().toISOString(),
        requirements: [request.message],
        draftIds: analysis.requirementIds,
        sessions: [],
        analysis,
        notes: ['模拟模式不会调用真实模型或公网。'],
      },
    }
  }

  const dto = await requestJson<AgentTurnResponseDTO>(
    '/api/agent-chat/turn',
    {
      method: 'POST',
      body: JSON.stringify({
        conversation_id: request.conversationId,
        message: request.message,
        history: request.history,
        analysis_summary: request.analysisSummary,
      }),
    },
    { signal: options?.signal, timeoutMs: options?.timeoutMs },
  )

  return adaptAgentTurnResult(dto)
}

export async function sendAgentTurnStream(
  request: AgentTurnRequest,
  onEvent: (event: AgentTurnStreamEvent) => void,
  options?: { signal?: AbortSignal },
): Promise<AgentTurnResult> {
  const response = await fetch(`${apiBaseUrl}/api/agent-chat/turn/stream`, {
    method: 'POST',
    signal: options?.signal,
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({
      conversation_id: request.conversationId,
      message: request.message,
      history: request.history,
      analysis_summary: request.analysisSummary,
    }),
  })
  if (!response.ok || !response.body) {
    throw new ApiClientError(`HTTP_${response.status}`, 'Agent 服务暂时不可用，请稍后重试', response.status)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let completedResult: AgentTurnResult | null = null
  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done })
      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const eventName = block.match(/^event: (.+)$/m)?.[1]
        const data = block.match(/^data: (.+)$/m)?.[1]
        if (eventName && data) {
          const payload = JSON.parse(data) as AgentTurnResponseDTO | AgentTurnResponseDTO['events'][number] | { code: string; message: string }
          if (eventName === 'agent_event') {
            const event = payload as AgentTurnResponseDTO['events'][number]
            onEvent({ kind: event.kind, label: event.label, detail: event.detail, status: event.status, toolName: event.tool_name })
          }
          if (eventName === 'complete') {
            completedResult = adaptAgentTurnResult(payload as AgentTurnResponseDTO)
            void reader.cancel()
            return completedResult
          }
          if (eventName === 'error') {
            const errorPayload = payload as AgentStreamErrorPayload
            throw new ApiClientError(
              errorPayload.code || 'AGENT_STREAM_FAILED',
              errorPayload.detail || errorPayload.message || 'Agent 执行未完成，请稍后重试',
              0,
            )
          }
        }
        boundary = buffer.indexOf('\n\n')
      }
      if (done) break
    }
  } finally {
    try {
      reader.releaseLock()
    } catch {
      // reader.cancel() may already release/close the stream in some browsers.
    }
  }
  if (completedResult) return completedResult
  throw new ApiClientError('AGENT_STREAM_INCOMPLETE', 'Agent 事件流意外结束，请稍后重试', 0)
}

function adaptAgentTurnResult(dto: AgentTurnResponseDTO): AgentTurnResult {
  return {
    conversationId: dto.conversation_id,
    action: dto.action,
    answer: dto.answer,
    events: dto.events.map((event) => ({
      kind: event.kind,
      label: event.label,
      detail: event.detail,
      status: event.status,
      toolName: event.tool_name,
    })),
    citations: dto.citations.map((citation) => ({
      sourceKind: citation.source_kind,
      title: citation.title,
      excerpt: citation.excerpt,
      sourceUrl: citation.source_url,
      jurisdictionId: citation.jurisdiction_id,
      documentId: citation.document_id,
      policyId: citation.policy_id,
      issuer: citation.issuer,
      documentNumber: citation.document_number,
      locator: citation.locator,
      supportStatus: citation.support_status,
    })),
    pipeline: dto.pipeline ? adaptPipelineResult(dto.pipeline) : null,
  }
}
