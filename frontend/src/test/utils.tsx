import { QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'
import { createQueryClient } from '../queryClient'
import { routes } from '../router'

export type Handler = (request: Request) => Response | Promise<Response> | undefined

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

/** Stubs fetch with a list of handlers; records every request; unmatched requests fail loudly. */
export function mockApi(...handlers: Handler[]) {
  const requests: Request[] = []
  vi.stubGlobal('fetch', async (request: Request) => {
    requests.push(request.clone())
    for (const handler of handlers) {
      const response = await handler(request)
      if (response) return response
    }
    throw new Error(`Unmocked request: ${request.method} ${new URL(request.url).pathname}`)
  })
  return requests
}

export const route =
  (method: string, path: string, respond: (request: Request) => Response | Promise<Response>): Handler =>
  (request) =>
    request.method === method && new URL(request.url).pathname === path ? respond(request) : undefined

/** Renders the real route table at a path with a fresh query client (no retries). */
export function renderAt(path: string) {
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, queryClient }
}

export const WS = '11111111-1111-4111-8111-111111111111'
export const OTHER_WS = '22222222-2222-4222-8222-222222222222'
export const PROJECT = '33333333-3333-4333-8333-333333333333'

export const me = {
  id: '44444444-4444-4444-8444-444444444444',
  email: 'ada@example.com',
  display_name: 'Ada',
  sign_in_methods: ['password'],
  workspaces: [
    { id: WS, name: 'Ada personal', role: 'owner', max_autonomy: 'supervised' },
    { id: OTHER_WS, name: 'Team', role: 'member', max_autonomy: 'supervised' },
  ],
}
