import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const base = `/api/v1/w/${WS}/providers`
const kinds = [
  { id: 'anthropic', label: 'Anthropic (Claude)', needs_key: true, base_url: 'https://api.anthropic.com', base_url_editable: false, example_model: 'claude-sonnet-5-5', local: false },
  { id: 'ollama', label: 'Ollama (on your computer)', needs_key: false, base_url: 'http://localhost:11434/v1', base_url_editable: true, example_model: 'llama3.2', local: true },
]
const conn = {
  id: 'c1', kind: 'anthropic', label: 'Claude', base_url: 'https://api.anthropic.com', model: 'claude-sonnet-5-5',
  has_key: true, key_hint: '…abcd', enabled: true, is_default: true, last_status: null, last_error: null,
  last_checked_at: null, created_at: '',
}

describe('models page', () => {
  it('connects a provider with a key, shows only the hint, and tries a prompt', async () => {
    let connections: object[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `${base}/kinds`, () => json(kinds)),
      route('GET', `${base}/usage`, () => json([])),
      route('GET', base, () => json({ can_manage: true, keys_can_be_saved: true, private_urls_allowed: false, connections })),
      route('POST', base, () => {
        connections = [conn]
        return json(conn, 201)
      }),
      route('POST', `${base}/c1/try`, () => json({ ok: true, text: 'BVA tests the edges.', model: 'claude-sonnet-5-5', input_tokens: 9, output_tokens: 6 })),
    )
    renderAt(`/w/${WS}/models`)
    const user = userEvent.setup()
    expect(await screen.findByText('No models connected. FORGE uses its own engine.')).toBeDefined()
    await screen.findByRole('option', { name: 'Anthropic (Claude)' })
    await user.type(screen.getByLabelText(/API key/), 'sk-ant-secret-abcd')
    await user.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText(/key …abcd/)).toBeDefined()
    expect(document.body.textContent).not.toContain('sk-ant-secret')
    const post = requests.find((r) => r.method === 'POST' && new URL(r.url).pathname === base)
    expect(await post?.json()).toMatchObject({ kind: 'anthropic', label: 'Anthropic (Claude)', model: 'claude-sonnet-5-5', api_key: 'sk-ant-secret-abcd', base_url: null, is_default: true })
    expect((screen.getByLabelText(/API key/) as HTMLInputElement).value).toBe('')

    await user.click(screen.getByRole('button', { name: 'Try it' }))
    expect(await screen.findByRole('status', { name: 'Answer from Claude' })).toBeDefined()
    expect(screen.getByText(/BVA tests the edges\. \(claude-sonnet-5-5, 15 tokens\)/)).toBeDefined()
  })

  it('members see connections but no management controls', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `${base}/kinds`, () => json(kinds)),
      route('GET', `${base}/usage`, () => json([])),
      route('GET', base, () => json({ can_manage: false, keys_can_be_saved: false, private_urls_allowed: false, connections: [conn] })),
    )
    renderAt(`/w/${WS}/models`)
    expect(await screen.findByText('Claude')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Connect a model' })).toBeNull()
    expect(screen.getByRole('note').textContent).toContain('PROVIDER_KEYS_ENCRYPTION_KEY')
    expect(screen.getByRole('button', { name: 'Try it' })).toBeDefined()
  })
})
