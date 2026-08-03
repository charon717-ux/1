import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiClientError } from './errors'
import { apiMode, requestJson, REQUEST_TIMEOUT_MS } from './client'
import { USER_CANCEL_REASON } from './abortSignals'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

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

  it('surfaces a network rejection as NETWORK_UNAVAILABLE (never as a timeout)', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    let caught: unknown
    try {
      await requestJson('/api/x')
    } catch (err) {
      caught = err
    }
    expect(caught).toBeInstanceOf(ApiClientError)
    expect((caught as ApiClientError).code).toBe('NETWORK_UNAVAILABLE')
    expect((caught as ApiClientError).isNetwork).toBe(true)
  })
})

function pendingFetchThatRejectsOnAbort(): ReturnType<typeof vi.fn> {
  return vi.fn((_url: string, init?: RequestInit) =>
    new Promise<never>((_resolve, reject) => {
      init?.signal?.addEventListener(
        'abort',
        () => reject(new DOMException('The operation was aborted.', 'AbortError')),
        { once: true },
      )
    }),
  )
}

describe('requestJson timeout and cancellation composition', () => {
  it('times out and classifies as REQUEST_TIMEOUT when no caller signal is given', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', pendingFetchThatRejectsOnAbort())
    const promise = requestJson('/api/x', undefined, { timeoutMs: 1000 })
    vi.advanceTimersByTime(1000)
    await expect(promise).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT' })
  })

  it('still times out when an external (untriggered) caller signal is present', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', pendingFetchThatRejectsOnAbort())
    const caller = new AbortController()
    const promise = requestJson('/api/x', undefined, { signal: caller.signal, timeoutMs: 1000 })
    vi.advanceTimersByTime(1000)
    await expect(promise).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT' })
    expect(caller.signal.aborted).toBe(false)
  })

  it('classifies an externally-triggered abort as REQUEST_ABORTED_BY_USER', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', pendingFetchThatRejectsOnAbort())
    const caller = new AbortController()
    const promise = requestJson('/api/x', undefined, { signal: caller.signal, timeoutMs: 10_000 })
    caller.abort(USER_CANCEL_REASON)
    await expect(promise).rejects.toMatchObject({ code: 'REQUEST_ABORTED_BY_USER' })
  })

  it('classifies a timeout as REQUEST_TIMEOUT even with an external caller signal present', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', pendingFetchThatRejectsOnAbort())
    const caller = new AbortController()
    const promise = requestJson('/api/x', undefined, { signal: caller.signal, timeoutMs: 1000 })
    vi.advanceTimersByTime(1000)
    await expect(promise).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT' })
  })

  it('clears the timeout timer after a successful response', async () => {
    vi.useFakeTimers()
    const clearSpy = vi.spyOn(globalThis, 'clearTimeout')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 })))
    const result = await requestJson<{ ok: boolean }>('/api/x', undefined, { timeoutMs: 5000 })
    expect(result).toMatchObject({ ok: true })
    expect(clearSpy).toHaveBeenCalled()
    // Advancing past the original timeout must not reject a settled request.
    vi.advanceTimersByTime(5000)
  })

  it('removes its abort listeners after the request settles', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 200 })))
    const caller = new AbortController()
    const removeSpy = vi.spyOn(caller.signal, 'removeEventListener')
    await requestJson('/api/x', undefined, { signal: caller.signal, timeoutMs: 1000 })
    if (typeof (AbortSignal as unknown as { any?: unknown }).any !== 'function') {
      expect(removeSpy).toHaveBeenCalledWith('abort', expect.any(Function))
    }
  })

  it('exposes a configurable request timeout ceiling', () => {
    expect(REQUEST_TIMEOUT_MS).toBeGreaterThan(0)
  })
})
