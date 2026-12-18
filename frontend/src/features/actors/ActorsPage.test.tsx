import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, OTHER_WS, renderAt, route, WS } from '../../test/utils'

const base = `/api/v1/w/${WS}/actors`
const claude = {
  id: 'a1', kind: 'llm_client', name: 'Claude', provider: 'anthropic', description: '',
  responsible_user_id: me.id, disabled: false, active_tokens: 0, last_used_at: null, created_at: '',
}
const token = {
  id: 't1', name: 'desktop', prefix: 'fgt_AbCdEfGh', created_at: '', expires_at: null, last_used_at: null,
  revoked: false,
}

describe('AI actors page', () => {
  it('adds an actor, issues a token shown once, and revokes it', async () => {
    let actors: object[] = []
    let tokens: object[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', base, () => json(actors)),
      route('POST', base, () => {
        actors = [claude]
        return json(claude, 201)
      }),
      route('GET', `${base}/a1/tokens`, () => json(tokens)),
      route('POST', `${base}/a1/tokens`, () => {
        tokens = [token]
        return json({ ...token, token: 'fgt_AbCdEfGh-the-whole-secret' }, 201)
      }),
      route('DELETE', `${base}/a1/tokens/t1`, () => {
        tokens = [{ ...token, revoked: true }]
        return new Response(null, { status: 204 })
      }),
    )
    renderAt(`/w/${WS}/actors`)
    const user = userEvent.setup()
    expect(await screen.findByText('No AI actors yet.')).toBeDefined()

    await user.type(screen.getByLabelText(/^Name/), 'Claude')
    await user.type(screen.getByLabelText(/Provider/), 'anthropic')
    await user.click(screen.getByRole('button', { name: 'Add actor' }))
    expect(await screen.findByText('Claude')).toBeDefined()
    const post = requests.find((r) => r.method === 'POST' && new URL(r.url).pathname === base)
    expect(await post?.json()).toEqual({ kind: 'llm_client', name: 'Claude', provider: 'anthropic', description: '' })

    await user.click(screen.getByRole('button', { name: 'Tokens' }))
    await user.type(await screen.findByLabelText(/Token name/), 'desktop')
    await user.click(screen.getByRole('button', { name: 'Create token' }))
    expect(await screen.findByText('fgt_AbCdEfGh-the-whole-secret')).toBeDefined()
    const issue = requests.find((r) => r.method === 'POST' && new URL(r.url).pathname === `${base}/a1/tokens`)
    expect(await issue?.json()).toEqual({ name: 'desktop', expires_in_days: 90 })

    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(document.body.textContent).not.toContain('the-whole-secret')
    await user.click(await screen.findByRole('button', { name: 'Revoke desktop' }))
    expect(await screen.findByText(/revoked/)).toBeDefined()
  })

  it('renames an actor and says when the token could not be copied', async () => {
    let actors: object[] = [claude]
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', base, () => json(actors)),
      route('PATCH', `${base}/a1`, () => {
        actors = [{ ...claude, name: 'Claude Desktop' }]
        return json(actors[0])
      }),
      route('GET', `${base}/a1/tokens`, () => json([])),
      route('POST', `${base}/a1/tokens`, () => json({ ...token, token: 'fgt_secret-to-copy' }, 201)),
    )
    renderAt(`/w/${WS}/actors`)
    const user = userEvent.setup()
    // After setup, which installs its own clipboard: this browser has none.
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })

    await user.click(await screen.findByRole('button', { name: 'Rename' }))
    const field = screen.getByLabelText(/New name for Claude/)
    await user.clear(field)
    await user.type(field, 'Claude Desktop')
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    expect(await screen.findByText('Claude Desktop')).toBeDefined()
    const patch = requests.find((r) => r.method === 'PATCH')
    expect(await patch?.json()).toEqual({ name: 'Claude Desktop' })

    await user.click(screen.getByRole('button', { name: 'Tokens' }))
    await user.type(await screen.findByLabelText(/Token name/), 'desktop')
    await user.click(screen.getByRole('button', { name: 'Create token' }))
    await user.click(await screen.findByRole('button', { name: 'Copy' }))
    expect(await screen.findByText(/Couldn.t copy automatically/)).toBeDefined()
    expect(screen.getByText('fgt_secret-to-copy')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Copied' })).toBeNull()
  })

  it('shows members the list without management controls', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${OTHER_WS}/actors`, () => json([{ ...claude, active_tokens: 2 }])),
    )
    renderAt(`/w/${OTHER_WS}/actors`)

    expect(await screen.findByText('Claude')).toBeDefined()
    expect(screen.getByText(/2 active tokens/)).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Tokens' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Add actor' })).toBeNull()
  })
})
