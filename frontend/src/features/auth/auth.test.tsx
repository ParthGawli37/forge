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
    expect(await screen.findByRole('heading', { name: 'What should we test?' })).toBeDefined()
    expect(router.state.location.pathname).toBe(`/w/${WS}`)
  })

  it('redirects away from a workspace the user does not belong to', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [], total: 0, limit: 50, offset: 0 })),
    )
    const { router } = renderAt('/w/99999999-9999-4999-8999-999999999999')
    await screen.findByRole('heading', { name: 'What should we test?' })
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

const methods = (m: { password?: boolean; google?: boolean; local?: boolean }) =>
  route('GET', '/api/v1/auth/methods', () => json({ password: true, google: false, local: false, ...m }))

describe('sign in with Google', () => {
  it('offers Continue with Google as a full-page link to the backend', async () => {
    mockApi(unauthenticated, methods({ google: true }))
    renderAt('/login')
    const button = await screen.findByRole('link', { name: 'Continue with Google' })
    expect(button.getAttribute('href')).toBe('/api/v1/auth/google/start')
    expect(screen.getByLabelText('Email')).toBeDefined() // password stays as the fallback
  })

  it('shows only Google when passwords are turned off', async () => {
    mockApi(unauthenticated, methods({ google: true, password: false }))
    renderAt('/login')
    await screen.findByRole('link', { name: 'Continue with Google' })
    expect(screen.queryByLabelText('Email')).toBeNull()
    expect(screen.queryByRole('link', { name: 'Create an account' })).toBeNull()
  })

  it('hides Google where it is not set up', async () => {
    const requests = mockApi(unauthenticated, methods({}))
    renderAt('/login')
    await waitFor(() => expect(requests.some((r) => r.url.endsWith('/auth/methods'))).toBe(true))
    expect(await screen.findByLabelText('Email')).toBeDefined()
    expect(screen.queryByRole('link', { name: 'Continue with Google' })).toBeNull()
  })

  it('explains why a Google sign-in came back without signing in', async () => {
    mockApi(unauthenticated, methods({ google: true }))
    renderAt('/login?error=google_account_exists')
    expect((await screen.findByRole('alert')).textContent).toContain('Log in with your password, then connect Google')
  })

  it('lets a signed-in user connect Google from Account', async () => {
    mockApi(route('GET', '/api/v1/auth/me', () => json(me)), methods({ google: true }))
    renderAt('/account')
    const link = await screen.findByRole('link', { name: 'Connect Google' })
    expect(link.getAttribute('href')).toBe('/api/v1/auth/google/start?intent=link')
    expect(screen.getByText('Email and password')).toBeDefined()
  })

  it('confirms a connected Google account', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json({ ...me, sign_in_methods: ['password', 'google'] })),
      methods({ google: true }),
    )
    renderAt('/account?google=linked')
    expect((await screen.findByRole('status')).textContent).toContain('Google is connected')
    expect(screen.getByText('Email and password, Google')).toBeDefined()
    expect(screen.queryByRole('link', { name: 'Connect Google' })).toBeNull()
  })
})

describe('local mode', () => {
  it('skips the login page and goes straight to the dashboard', async () => {
    let signedIn = false
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () =>
        signedIn ? json(me) : json({ error: { code: 'unauthenticated', message: 'x' } }, 401),
      ),
      methods({ local: true }),
      route('POST', '/api/v1/auth/local', () => {
        signedIn = true
        return json({ id: me.id, email: me.email, display_name: me.display_name })
      }),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [], total: 0, limit: 50, offset: 0 })),
    )
    const { router } = renderAt(`/w/${WS}`)
    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}`))
    expect(await screen.findByRole('heading', { name: 'What should we test?' })).toBeDefined()
    expect(requests.filter((r) => r.method === 'POST' && r.url.endsWith('/auth/local'))).toHaveLength(1)
    expect(screen.queryByRole('button', { name: /Log out/ })).toBeNull()
  })

  it('says so when local mode is refused', async () => {
    mockApi(
      unauthenticated,
      methods({ local: true }),
      route('POST', '/api/v1/auth/local', () =>
        json({ error: { code: 'local_mode_refused', message: 'Local mode works only from this computer (localhost).' } }, 403),
      ),
    )
    renderAt('/login')
    expect((await screen.findByRole('alert')).textContent).toContain('only from this computer')
  })
})
