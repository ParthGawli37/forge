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

const methods = (models: boolean) =>
  route('GET', '/api/v1/auth/methods', () => json({ password: true, google: false, local: false, models }))

describe('models page', () => {
  it('connects a provider with a key, shows only the hint, and tries a prompt', async () => {
    let connections: object[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      methods(true),
      route('GET', `${base}/kinds`, () => json(kinds)),
      route('GET', `${base}/usage`, () => json([])),
      route('GET', base, () => json({ can_manage: true, keys_can_be_saved: true, private_urls_allowed: false, connections })),
      route('POST', base, () => {
        connections = [conn]
        return json(conn, 201)
      }),
      route('POST', `${base}/models`, () =>
        json({ ok: true, error: null, models: [
          { id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5' }, { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5' }] }),
      ),
      route('POST', `${base}/c1/try`, () => json({ ok: true, text: 'BVA tests the edges.', model: 'claude-sonnet-5-5', input_tokens: 9, output_tokens: 6 })),
    )
    renderAt(`/w/${WS}/models`)
    const user = userEvent.setup()
    expect(await screen.findByText('No models connected. FORGE uses its own engine.')).toBeDefined()
    await screen.findByRole('option', { name: 'Anthropic (Claude)' })
    // choosing a provider fills the name and address; entering the key loads its models
    expect((screen.getByLabelText(/Name/) as HTMLInputElement).value).toBe('Anthropic (Claude)')
    expect((screen.getByLabelText(/Server address/) as HTMLInputElement).value).toBe('https://api.anthropic.com')
    expect(screen.getByText("Enter your API key to load Anthropic (Claude)'s models.")).toBeDefined()
    await user.type(screen.getByLabelText(/API key/), 'sk-ant-secret-abcd')
    expect(await screen.findByText('2 models available from Anthropic (Claude).', {}, { timeout: 3000 })).toBeDefined()
    const modelsCall = requests.find((r) => new URL(r.url).pathname === `${base}/models`)
    expect(await modelsCall?.json()).toEqual({ kind: 'anthropic', base_url: null, api_key: 'sk-ant-secret-abcd' })
    expect((screen.getByRole('combobox', { name: /Model/ }) as HTMLSelectElement).value).toBe('claude-sonnet-5-5')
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

  it('falls back to typing the model when the list cannot be loaded', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      methods(true),
      route('GET', `${base}/kinds`, () => json(kinds)),
      route('GET', `${base}/usage`, () => json([])),
      route('GET', base, () => json({ can_manage: true, keys_can_be_saved: true, private_urls_allowed: false, connections: [] })),
      route('POST', `${base}/models`, () => json({ ok: false, models: [], error: 'ollama: Could not reach the server' })),
    )
    renderAt(`/w/${WS}/models`)
    const user = userEvent.setup()
    await screen.findByRole('option', { name: 'Ollama (on your computer)' })
    await user.selectOptions(screen.getByLabelText('Provider'), 'ollama')
    expect((screen.getByLabelText(/Name/) as HTMLInputElement).value).toBe('Ollama (on your computer)')
    expect(
      await screen.findByText(/Couldn't load the model list: ollama: Could not reach the server\. Type the model id instead\./, {}, { timeout: 3000 }),
    ).toBeDefined()
    expect(screen.getByRole('textbox', { name: /Model/ })).toBeDefined()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDefined()
  })

  it('members see connections but no management controls', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      methods(true),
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

  it('is hidden when this install has model connections switched off', async () => {
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      methods(false),
      route('GET', `/api/v1/w/${WS}/actors`, () => json([])),
    )
    renderAt(`/w/${WS}/models`)
    expect(await screen.findByRole('heading', { name: 'AI actors', level: 1 })).toBeDefined()
    expect(screen.queryByRole('link', { name: 'Models' })).toBeNull()
    expect(screen.getByRole('link', { name: 'AI actors' })).toBeDefined()
    expect(requests.some((r) => new URL(r.url).pathname.startsWith(base))).toBe(false)
  })
})
