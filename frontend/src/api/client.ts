import createClient, { type Middleware } from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']

/** Every state-changing request must carry this header (backend CSRF check). */
export const CSRF_HEADER = 'x-forge-csrf'

const csrf: Middleware = {
  onRequest({ request }) {
    request.headers.set(CSRF_HEADER, '1')
    return request
  },
}

/**
 * Typed API client generated from the backend's OpenAPI schema.
 * Same-origin requests send the httpOnly session cookie automatically; JavaScript never sees it.
 */
export const api = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? '',
  credentials: 'same-origin',
  // Resolved per call (not captured once) so tests can stub fetch.
  fetch: (request: Request) => globalThis.fetch(request),
})
api.use(csrf)

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

type ErrorBody = { error?: { code?: string; message?: string } }

/** Turns an openapi-fetch result into data or a thrown ApiError with the backend's error code. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const body = (result.error ?? {}) as ErrorBody
    throw new ApiError(
      result.response.status,
      body.error?.code ?? 'http_error',
      body.error?.message ?? `Request failed (${result.response.status})`,
    )
  }
  return result.data as T
}
