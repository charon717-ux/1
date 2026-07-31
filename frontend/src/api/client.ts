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

// Real-mode JSON request. Throws ApiClientError on network or non-2xx.
export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = apiBaseUrl ? `${apiBaseUrl}${path}` : path
  let response: Response
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...init?.headers,
      },
    })
  } catch {
    throw new ApiClientError('NETWORK_UNAVAILABLE', '无法连接后端服务，请确认 API 已启动', 0, true)
  }
  if (!response.ok) throw await parseClientError(response)
  return (await response.json()) as T
}
