// Trace / execution-record contract.
//
// DTO shapes mirror the backend `NodeTrace` / `ToolExecutionRecord` schemas
// (snake_case). Components must never read these raw fields directly; they
// consume the `*ViewModel` shapes produced by the adapters in `src/adapters`.

export type NodeTraceStatus = 'success' | 'error' | 'timeout' | 'skipped'

export interface ToolRecordDTO {
  tool_name: string
  status: string
  input_summary: string | null
  output_summary: string | null
  latency_ms: number | null
  error_code: string | null
  token_usage: Record<string, number> | null
  retry_count: number
  started_at: string | null
}

export interface NodeTraceDTO {
  node_name: string
  started_at: string | null
  finished_at: string | null
  latency_ms: number | null
  status: NodeTraceStatus
  input_summary: string | null
  output_summary: string | null
  tool_records: ToolRecordDTO[]
  llm_calls_delta: number
  tool_calls_delta: number
  error_code: string | null
  retry_count: number
}

// ---- ViewModels (camelCase, consumed by UI) ----

export interface ToolRecordViewModel {
  toolName: string
  status: string
  inputSummary: string | null
  outputSummary: string | null
  latencyMs: number | null
  errorCode: string | null
  tokenUsage: Record<string, number> | null
  retryCount: number
  startedAt: string | null
}

export interface NodeTraceViewModel {
  nodeName: string
  startedAt: string | null
  finishedAt: string | null
  latencyMs: number | null
  status: NodeTraceStatus
  inputSummary: string | null
  outputSummary: string | null
  toolRecords: ToolRecordViewModel[]
  llmCallsDelta: number
  toolCallsDelta: number
  errorCode: string | null
  retryCount: number
}
