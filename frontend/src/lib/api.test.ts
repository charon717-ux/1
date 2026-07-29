import { describe, expect, it } from 'vitest'

import { ApiError, parseApiError } from './api'

describe('API error boundary', () => {
  it('uses stable server error codes without echoing an untrusted response body', async () => {
    const response = new Response(
      JSON.stringify({
        error: { code: 'DOCUMENT_QUARANTINED', message: 'Document quarantined' },
        raw: '13800138000',
      }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )

    const error = await parseApiError(response)

    expect(error).toBeInstanceOf(ApiError)
    expect(error.code).toBe('DOCUMENT_QUARANTINED')
    expect(error.message).toBe('Document quarantined')
    expect(String(error)).not.toContain('13800138000')
  })

  it('falls back to a bounded generic error for invalid JSON', async () => {
    const response = new Response('<private upstream error>', { status: 500 })

    const error = await parseApiError(response)

    expect(error.code).toBe('HTTP_500')
    expect(error.message).toBe('服务暂时不可用，请稍后重试')
    expect(String(error)).not.toContain('private upstream error')
  })
})
