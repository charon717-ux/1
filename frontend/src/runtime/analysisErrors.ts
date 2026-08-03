import { ApiClientError, ContractMismatchError } from '../api/errors'
import type { ErrorSnapshot } from '../state/sessionTypes'
import { isRetryableKind } from './retryPolicy'

export function errorSnapshot(error: unknown, now = new Date().toISOString()): ErrorSnapshot {
  if (error instanceof ContractMismatchError) return { kind: 'contract_mismatch', code: 'CONTRACT_MISMATCH', safeMessage: '前后端接口契约不一致，结果未被采纳。', httpStatus: null, occurredAt: now, retryable: false, detailsAvailable: true, requestId: null, validationIssues: [] }
  if (error instanceof ApiClientError) {
    const kind = error.code === 'REQUEST_TIMEOUT' ? 'timeout' : error.isNetwork ? 'network' : error.status === 401 ? 'authorization' : error.status === 403 ? 'forbidden' : error.status === 404 ? 'not_found' : error.status >= 500 ? 'server' : error.status >= 400 ? 'validation' : 'api_business'
    return { kind, code: error.code, safeMessage: error.message, httpStatus: error.status || null, occurredAt: now, retryable: isRetryableKind(kind), detailsAvailable: false, requestId: null, validationIssues: [] }
  }
  return { kind: 'unknown', code: 'CLIENT_REQUEST_FAILED', safeMessage: '分析请求失败，请稍后重试。', httpStatus: null, occurredAt: now, retryable: false, detailsAvailable: false, requestId: null, validationIssues: [] }
}

export function userAbortSnapshot(now = new Date().toISOString()): ErrorSnapshot {
  return { kind: 'aborted_by_user', code: 'REQUEST_ABORTED_BY_USER', safeMessage: '已停止等待响应。后端同步任务可能仍在执行。', httpStatus: null, occurredAt: now, retryable: true, detailsAvailable: false, requestId: null, validationIssues: [] }
}
