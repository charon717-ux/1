import { ApiClientError } from './errors'
import { classifyAbortReason, combineAbortSignals, TIMEOUT_REASON } from './abortSignals'

export type ApiMode = 'mock' | 'real'

// Mode is controlled by build-time env vars (see vite-env.d.ts):
//   VITE_API_MODE=real  -> hit the backend
//   anything else       -> mock provider (default, clearly labelled in the UI)
//
// IMPORTANT: real mode never silently falls back to mock on failure. A failure
// in real mode surfaces as an ApiClientError so the UI can show an honest error.
const configuredMode = import.meta.env.VITE_API_MODE
export const apiMode: ApiMode = configuredMode === 'real' ? 'real' : 'mock'
export const apiBaseUrl: string = import.meta.env.VITE_API_BASE_URL ?? ''

export function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timeoutId = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(timeoutId)
      reject(new DOMException('Request aborted by user', 'AbortError'))
    }, { once: true })
  })
}

// Real-mode requests abort if they exceed this ceiling (no UI cancel yet — the
// signal plumbing exists so a cancel button can be wired later without a
// contract change). Set to 0 to disable. The resolved value may be overridden
// at build time via VITE_API_TIMEOUT_MS (used by the Real E2E timeout test to
// exercise the client timeout without waiting two minutes — this is a normal
// client-side ceiling, not a debug backdoor and it never forges a response).
export const DEFAULT_REQUEST_TIMEOUT_MS = 120_000

const configuredTimeoutMs = Number(import.meta.env.VITE_API_TIMEOUT_MS)
export const REQUEST_TIMEOUT_MS =
  Number.isFinite(configuredTimeoutMs) && configuredTimeoutMs > 0 ? configuredTimeoutMs : DEFAULT_REQUEST_TIMEOUT_MS

async function parseClientError(response: Response): Promise<ApiClientError> {
  try {
    const payload = (await response.json()) as {
      error?: { code?: unknown; message?: unknown }
    }
    const code =
      typeof payload.error?.code === 'string' ? payload.error.code : `HTTP_${response.status}`
    const message =
      typeof payload.error?.message === 'string'
        ? payload.error.message
        : '服务暂时不可用，请稍后重试'
    return new ApiClientError(code, message, response.status)
  } catch {
    return new ApiClientError(`HTTP_${response.status}`, '服务暂时不可用，请稍后重试', response.status)
  }
}

export interface RequestOptions {
  signal?: AbortSignal
  timeoutMs?: number
}

// Real-mode JSON request. Throws ApiClientError on network or non-2xx.
// Never silently falls back to mock — a real-mode failure is an explicit error.
//
// Cancellation guarantees:
//   * An internal timeout controller is ALWAYS created when timeoutMs > 0,
//     regardless of whether the caller passed its own AbortSignal. The two are
//     combined so that whichever fires first aborts the fetch.
//   * The abort reason is classified so a user cancellation is never reported
//     as a timeout, and a timeout is never reported as a network error. The
//     first trigger wins — a late signal cannot re-classify the error.
export async function requestJson<T>(path: string, init?: RequestInit, options?: RequestOptions): Promise<T> {
  const url = apiBaseUrl ? `${apiBaseUrl}${path}` : path

  const timeoutMs = options?.timeoutMs ?? REQUEST_TIMEOUT_MS
  const timeoutController = timeoutMs > 0 ? new AbortController() : null
  let timeoutId: ReturnType<typeof setTimeout> | undefined

  if (timeoutController) {
    timeoutId = setTimeout(() => timeoutController.abort(TIMEOUT_REASON), timeoutMs)
  }

  const { signal: combinedSignal, cleanup } = combineAbortSignals({
    callerSignal: options?.signal,
    timeoutSignal: (timeoutController?.signal ?? new AbortController().signal),
  })

  let response: Response
  try {
    response = await fetch(url, {
      ...init,
      signal: combinedSignal,
      headers: {
        ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...init?.headers,
      },
    })
  } catch (error) {
    // When a timeout or user-cancel aborts the fetch through an HTTP proxy
    // (e.g. Vite dev server), the browser may deliver a network-level error
    // (TypeError / ECONNRESET) instead of a clean AbortError.  Detect this
    // by checking whether the combined signal *was* aborted — if so, classify
    // from the abort reason so that timeouts surface as REQUEST_TIMEOUT, not
    // NETWORK_UNAVAILABLE.
    if (combinedSignal.aborted) {
      const category = classifyAbortReason(combinedSignal.reason)
      if (category === 'timeout') {
        throw new ApiClientError('REQUEST_TIMEOUT', '请求超时，请稍后重试或检查服务状态', 0, false)
      }
      throw new ApiClientError('REQUEST_ABORTED_BY_USER', '已停止等待响应。后端同步任务可能仍在执行。', 0, false)
    }
    if (error instanceof DOMException && error.name === 'AbortError') {
      const category = classifyAbortReason(combinedSignal.reason)
      if (category === 'timeout') {
        throw new ApiClientError('REQUEST_TIMEOUT', '请求超时，请稍后重试或检查服务状态', 0, false)
      }
      throw new ApiClientError('REQUEST_ABORTED_BY_USER', '已停止等待响应。后端同步任务可能仍在执行。', 0, false)
    }
    throw new ApiClientError('NETWORK_UNAVAILABLE', '无法连接后端服务，请确认 API 已启动', 0, true)
  } finally {
    if (timeoutId !== undefined) clearTimeout(timeoutId)
    cleanup()
  }

  if (!response.ok) throw await parseClientError(response)
  return (await response.json()) as T
}
