import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiClientError } from './errors'
import { apiMode, requestJson } from './client'

afterEach(() => vi.unstubAllGlobals())

describe('api client', () => {
  it('resolves a valid mode value at import time', () => {
    expect(['mock', 'real']).toContain(apiMode)
  })

  it('throws ApiClientError with network flag when fetch rejects', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    let caught: unknown
    try {
      await requestJson('/api/x')
    } catch (err) {
      caught = err
    }
    expect(caught).toBeInstanceOf(ApiClientError)
    expect((caught as ApiClientError).isNetwork).toBe(true)
  })

  it('maps a non-2xx JSON error body to a stable code', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: { code: 'DOCUMENT_QUARANTINED', message: 'quarantined' } }), {
          status: 422,
        }),
      ),
    )
    let caught: unknown
    try {
      await requestJson('/api/x')
    } catch (err) {
      caught = err
    }
    expect(caught).toBeInstanceOf(ApiClientError)
    expect((caught as ApiClientError).code).toBe('DOCUMENT_QUARANTINED')
  })
})
