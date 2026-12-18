import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const DOC = '77777777-7777-4777-8777-777777777777'
const version = {
  number: 2, filename: 'login-v2.md', format: 'md', size_bytes: 2048, char_count: 900, passage_count: 3,
  truncated: false, note: '', uploaded_by: null, uploaded_by_actor: null, created_at: '2026-12-18T10:00:00Z',
}  // fmt: skip
const doc = {
  id: DOC, project_id: PROJECT, title: 'Login spec', current_version: 2, created_by: null,
  created_at: '2026-12-18T09:00:00Z', updated_at: '2026-12-18T10:00:00Z', current: version,
}  // fmt: skip
const BASE = `/api/v1/w/${WS}`

describe('project documents', () => {
  it('lists documents, uploads one, searches with citations and reads passages', async () => {
    let docs: unknown[] = [doc]
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `${BASE}/projects/${PROJECT}/documents`, () => json(docs)),
      route('POST', `${BASE}/projects/${PROJECT}/documents`, () => {
        const added = { ...doc, id: 'new', title: 'Cart rules', current_version: 1, current: { ...version, number: 1 } }
        docs = [added, doc]
        return json(added, 201)
      }),
      route('GET', `${BASE}/documents/search`, () =>
        json([
          {
            document_id: DOC, project_id: PROJECT, title: 'Login spec', version: 2, passage: 1, locator: 'lines 1-3',
            heading: 'Login', snippet: 'the account is [[locked]] for 30 minutes', content: '...',
            citation: 'Login spec v2, lines 1-3', match: 'all',
          },
        ]),
      ),
      route('GET', `${BASE}/documents/${DOC}/passages`, () =>
        json({
          document_id: DOC, title: 'Login spec', version: 2, total: 3,
          items: [{ ordinal: 1, locator: 'lines 1-3', heading: 'Login', content: 'Users sign in with a code.' }],
        }),
      ),
    )  // fmt: skip
    const user = userEvent.setup()
    renderAt(`/w/${WS}/projects/${PROJECT}/documents`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Project documents' })).toBeDefined()
    expect(await screen.findByText(/v2 · login-v2.md · 2 KB · 3 passages/)).toBeDefined()

    const form = screen.getByRole('form', { name: 'Upload a document' })
    await user.upload(within(form).getByLabelText(/^File/), new File(['# Cart'], 'cart.md', { type: 'text/markdown' }))
    await user.type(within(form).getByLabelText(/^Title/), 'Cart rules')
    await user.click(within(form).getByRole('button', { name: 'Upload document' }))
    expect(await within(form).findByRole('status')).toHaveProperty('textContent', 'Added Cart rules: 3 passages.')
    const sent = requests.find((r) => r.method === 'POST')!
    const body = await sent.formData()
    expect(body.get('title')).toBe('Cart rules')
    expect(body.get('file')).toHaveProperty('size', 6)

    await user.type(screen.getByLabelText('Search the documents'), 'account locked')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('Login spec v2, lines 1-3')).toBeDefined()
    expect(screen.getByText('locked').tagName).toBe('MARK')
    const search = requests.find((r) => r.url.includes('/documents/search'))!
    const params = new URL(search.url).searchParams
    expect([params.get('q'), params.get('project_id')]).toEqual(['account locked', PROJECT])

    await user.click(screen.getByRole('button', { name: 'Read Login spec' }))
    const passages = await screen.findByRole('list', { name: 'Passages of Login spec' })
    expect(within(passages).getByText('Users sign in with a code.')).toBeDefined()
    expect(within(passages).getByText(/first 1 of 3 passages/)).toBeDefined()
    expect(screen.getByRole('link', { name: 'Download Login spec' }).getAttribute('href')).toBe(
      `${BASE}/documents/${DOC}/versions/2/file`,
    )
  })

  it('shows the empty state and the server error for a bad file', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `${BASE}/projects/${PROJECT}/documents`, () => json([])),
      route('POST', `${BASE}/projects/${PROJECT}/documents`, () =>
        json({ error: { code: 'invalid', message: 'FORGE found no text in that file.' } }, 422),
      ),
    )
    const user = userEvent.setup()
    renderAt(`/w/${WS}/projects/${PROJECT}/documents`)

    expect(await screen.findByText(/No documents yet/)).toBeDefined()
    await user.upload(screen.getByLabelText(/^File/), new File(['\n'], 'blank.txt', { type: 'text/plain' }))
    await user.click(screen.getByRole('button', { name: 'Upload document' }))
    expect(await screen.findByText('FORGE found no text in that file.')).toBeDefined()
  })
})
