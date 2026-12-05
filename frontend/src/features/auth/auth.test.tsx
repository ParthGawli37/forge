import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const unauthenticated = route('GET', '/api/v1/auth/me', () =>
  json({ error: { code: 'unauthenticated', message: 'Not signed in' } }, 401),
)

describe('auth guard', () => {
  it('sends a signed-out visitor to the login page', async () => {
    mockApi(unauthenticated)
    const { router } = renderAt(`/w/${WS}`)
    expect(await screen.findByRole('heading', { name: 'Log in to FORGE' })).toBeDefined()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('sends a signed-in user from / to their first workspace', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [], total: 0, limit: 50, offset: 0 })),
    )
    const { router } = renderAt('/')
    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeDefined()
    expect(router.state.location.pathname).toBe(`/w/${WS}`)
  })

  it('redirects away from a workspace the user does not belong to', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [], total: 0, limit: 50, offset: 0 })),
    )
    const { router } = renderAt('/w/99999999-9999-4999-8999-999999999999')
    await screen.findByRole('heading', { name: 'Projects' })
    expect(router.state.location.pathname).toBe(`/w/${WS}`)
  })
})

describe('login form', () => {
  it('posts the credentials and enters the app', async () => {
    let signedIn = false
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () =>
        signedIn ? json(me) : json({ error: { code: 'unauthenticated', message: 'x' } }, 401),
      ),
      route('POST', '/api/v1/auth/login', () => {
        signedIn = true
        return json({ id: me.id, email: me.email, display_name: me.display_name })
      }),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [], total: 0, limit: 50, offset: 0 })),
    )
    const { router } = renderAt('/login')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: 'Log in' }))

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}`))
    const login = requests.find((r) => r.method === 'POST')!
    expect(await login.json()).toEqual({ email: 'ada@example.com', password: 'correct horse battery' })
    expect(login.headers.get('x-forge-csrf')).toBe('1')
  })

  it('shows the backend error on bad credentials', async () => {
    mockApi(
      unauthenticated,
      route('POST', '/api/v1/auth/login', () =>
        json({ error: { code: 'invalid_credentials', message: 'Invalid email or password' } }, 401),
      ),
    )
    renderAt('/login')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong password!!')
    await user.click(screen.getByRole('button', { name: 'Log in' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Invalid email or password')
  })
})
