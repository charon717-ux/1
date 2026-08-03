import type { RunErrorKind } from '../state/sessionTypes'

export const MAX_RETRY_ATTEMPTS = 3

const RETRYABLE_KINDS = new Set<RunErrorKind>(['network', 'timeout', 'server', 'interrupted', 'aborted_by_user'])

export function isRetryableKind(kind: RunErrorKind): boolean {
  return RETRYABLE_KINDS.has(kind)
}

export function retryBlockedReason(kind: RunErrorKind): string | null {
  if (isRetryableKind(kind)) return null
  if (kind === 'contract_mismatch') return '前后端接口契约不一致，需先修复契约后再分析。'
  if (kind === 'validation') return '请求校验未通过，请修正输入后新建分析。'
  if (kind === 'authorization' || kind === 'forbidden') return '当前权限不足，不能直接重试。'
  return '该运行状态不支持直接重试，请新建分析。'
}

// A `manual_intervention_required` run may only be re-executed when the
// underlying problem is a retryable tool / network / temporary-service issue.
// Security-class interventions (e.g. a prompt-injection signal) must NOT be
// quietly retried by the client — they require a human to clear them first.
const NON_RETRYABLE_INTERVENTION_CODES = new Set<string>([
  'PROMPT_INJECTION_SIGNAL_DETECTED',
])

export function manualInterventionRetryBlockedReason(errorCode: string | null | undefined): string | null {
  if (errorCode && NON_RETRYABLE_INTERVENTION_CODES.has(errorCode)) {
    return '该人工介入由安全阻断触发，不能直接重新执行；请由专业人员处理后新建分析。'
  }
  return null
}
