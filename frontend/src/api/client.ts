import { ApiClientError } from './errors'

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

export function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

// Real-mode requests abort if they exceed this ceiling (no UI cancel yet — the
// signal plumbing exists so a cancel button can be wired later without a
// contract change). Set to 0 to disable.
export const DEFAULT_REQUEST_TIMEOUT_MS = 120_000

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
export async function requestJson<T>(path: string, init?: RequestInit, options?: RequestOptions): Promise<T> {
  const url = apiBaseUrl ? `${apiBaseUrl}${path}` : path

  const timeoutMs = options?.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS
  let abortController: AbortController | null = null
  let signal: AbortSignal | undefined = options?.signal
  let timeoutId: ReturnType<typeof setTimeout> | undefined

  if (timeoutMs > 0 && !signal) {
    abortController = new AbortController()
    signal = abortController.signal
    timeoutId = setTimeout(() => abortController?.abort(), timeoutMs)
  }

  let response: Response
  try {
    response = await fetch(url, {
      ...init,
      signal,
      headers: {
        ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...init?.headers,
      },
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiClientError('REQUEST_TIMEOUT', '请求超时，请稍后重试或检查服务状态', 0, true)
    }
    throw new ApiClientError('NETWORK_UNAVAILABLE', '无法连接后端服务，请确认 API 已启动', 0, true)
  } finally {
    if (timeoutId !== undefined) clearTimeout(timeoutId)
  }

  if (!response.ok) throw await parseClientError(response)
  return (await response.json()) as T
}
