import type {
  NodeTraceDTO,
  NodeTraceViewModel,
  ToolRecordDTO,
  ToolRecordViewModel,
} from '../types/trace'

export function adaptToolRecord(dto: ToolRecordDTO): ToolRecordViewModel {
  return {
    toolName: dto.tool_name,
    status: dto.status,
    inputSummary: dto.input_summary,
    outputSummary: dto.output_summary,
    latencyMs: dto.latency_ms,
    errorCode: dto.error_code,
    tokenUsage: dto.token_usage,
    retryCount: dto.retry_count,
    startedAt: dto.started_at,
  }
}

export function adaptNodeTrace(dto: NodeTraceDTO): NodeTraceViewModel {
  return {
    nodeName: dto.node_name,
    startedAt: dto.started_at,
    finishedAt: dto.finished_at,
    latencyMs: dto.latency_ms,
    status: dto.status,
    inputSummary: dto.input_summary,
    outputSummary: dto.output_summary,
    toolRecords: (dto.tool_records ?? []).map(adaptToolRecord),
    llmCallsDelta: dto.llm_calls_delta,
    toolCallsDelta: dto.tool_calls_delta,
    errorCode: dto.error_code,
    retryCount: dto.retry_count,
  }
}
