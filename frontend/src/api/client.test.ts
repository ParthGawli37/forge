import { describe, expect, it, vi } from 'vitest'
import { api, ApiError, CSRF_HEADER, unwrap } from './client'

describe('api client', () => {
  it('sends the CSRF header on every request', async () => {
    const fetch = vi.fn(async (_request: Request) => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetch)
    await api.POST('/api/v1/auth/logout')
    const request = fetch.mock.calls[0][0]
    expect(request.headers.get(CSRF_HEADER)).toBe('1')
  })

  it('turns the backend error shape into an ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      async () =>
        new Response(JSON.stringify({ error: { code: 'not_found', message: 'Not found' } }), {
          status: 404,
          headers: { 'content-type': 'application/json' },
        }),
    )
    const result = await api.GET('/api/v1/auth/me')
    expect(() => unwrap(result)).toThrow(ApiError)
    try {
      unwrap(result)
    } catch (error) {
      expect(error).toMatchObject({ status: 404, code: 'not_found', message: 'Not found' })
    }
  })
})
