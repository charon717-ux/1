// Runtime contract validation for the hybrid-analysis response.
//
// This runs ONLY on the REAL backend path (see `hybridAnalysis.ts`). The mock
// path is trusted and never validated, so the 36 F1 mock tests are untouched.
//
// The checks are intentionally minimal and defensive: they fail closed (throw
// `ContractMismatchError`) whenever the response cannot be safely rendered, so
// a drifted or partial backend payload is surfaced as an explicit, honest error
// — never silently shown as a "success".

import { ContractMismatchError } from './errors'
import { FINAL_STATUS_VALUES } from '../types/analysis'
import type { HybridConflictAnalysisResponseDTO } from '../types/analysis'

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function validateAnalysisContract(
  payload: unknown,
): asserts payload is HybridConflictAnalysisResponseDTO {
  if (!isPlainObject(payload)) {
    throw new ContractMismatchError('响应不是对象')
  }

  // final_status is the single most important field — business state.
  if (typeof payload.final_status !== 'string' || !FINAL_STATUS_VALUES.has(payload.final_status)) {
    throw new ContractMismatchError(`final_status 非法或缺失：${String(payload.final_status)}`)
  }

  // Core identity + accounting must exist.
  if (typeof payload.analysis_id !== 'string') {
    throw new ContractMismatchError('analysis_id 缺失')
  }
  if (!isPlainObject(payload.usage)) {
    throw new ContractMismatchError('usage 缺失或类型错误')
  }

  // Collection shapes must be arrays (empty arrays are valid).
  for (const key of ['merged_relations', 'issues', 'node_traces', 'semantic_decisions', 'coordination_suggestions'] as const) {
    const value = payload[key]
    if (value !== undefined && value !== null && !Array.isArray(value)) {
      throw new ContractMismatchError(`${key} 不是数组`)
    }
  }

  // agent_trace may be an array or null; anything else is a drift.
  if (payload.agent_trace !== undefined && payload.agent_trace !== null && !Array.isArray(payload.agent_trace)) {
    throw new ContractMismatchError('agent_trace 不是数组')
  }

  // Every node trace entry must be a safe-to-parse object (no raw prompt /
  // key leakage can be introduced by a malformed list).
  const traces = payload.node_traces
  if (Array.isArray(traces)) {
    for (const trace of traces) {
      if (!isPlainObject(trace)) {
        throw new ContractMismatchError('node_trace 条目结构非法')
      }
    }
  }
}
