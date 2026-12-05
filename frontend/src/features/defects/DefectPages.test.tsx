import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'
import { actionLabel, prefillFromResult } from './labels'

const DEFECT = '66666666-6666-4666-8666-666666666666'
const projectUrl = `/api/v1/w/${WS}/projects/${PROJECT}`
const defectUrl = `/api/v1/w/${WS}/defects/${DEFECT}`
const members = [{ user_id: me.id, display_name: 'Ada', email: me.email, role: 'owner' }]
const summary = {
  id: DEFECT, project_id: PROJECT, number: 1, key: 'DEF-1', title: 'Coupon zeroes total', severity: 'major',
  priority: 'high', status: 'new', assignee_id: me.id, reported_by: me.id, test_result_id: null, duplicate_of_id: null, source: 'manual',
  reopen_count: 0, created_at: '', updated_at: '',
}
const defect = (over: Record<string, unknown> = {}) => ({
  ...summary, description: '', steps_to_reproduce: '1. Apply SAVE10', expected_result: 'Total -10%',
  actual_result: 'Total 0', environment: 'staging', test_case_id: null, signature: null,
  fixed_in: '', verified_in: '', resolution_note: '', closed_at: null,
  allowed_transitions: ['open', 'in_progress', 'rejected', 'deferred'], attachments: [], ...over,
})
const common = [
  route('GET', '/api/v1/auth/me', () => json(me)),
  route('GET', `/api/v1/w/${WS}/members`, () => json(members)),
  route('GET', projectUrl, () => json({ id: PROJECT, name: 'Checkout', description: '', created_at: '', updated_at: '' })),
]

describe('defect helpers', () => {
  it('labels a move back to open as a reopen only after a fix', () => {
    expect(actionLabel('new', 'open')).toBe('Accept')
    expect(actionLabel('fixed', 'open')).toBe('Reopen')
    expect(actionLabel('fixed', 'verified')).toBe('Verify fix')
  })

  it('prefills from a failed result up to the failed step', () => {
    const prefill = prefillFromResult(
      {
        id: 'r1', test_case_id: 'c1', position: 1, title: 'Pay by card', preconditions: 'Logged in', priority: 'high',
        suite_name: '', status: 'failed', note: '', executed_by: null, executed_at: null,
        location: '', browser: '', duration_ms: null, retries: 0, flaky: false, attachments: [],
        steps: [
          { id: 's1', action: 'Add item', expected: 'Cart 1' },
          { id: 's2', action: 'Pay', expected: 'Receipt' },
          { id: 's3', action: 'Open email', expected: 'Email arrives' },
        ],
        step_results: { s1: 'passed', s2: 'failed' },
      },
      'staging',
      'Card declined',
    )
    expect(prefill.steps_to_reproduce).toBe('Preconditions: Logged in\n1. Add item\n2. Pay')
    expect(prefill.expected_result).toBe('Receipt')
    expect(prefill).toMatchObject({ actual_result: 'Card declined', environment: 'staging', test_result_id: 'r1' })
  })
})

describe('defect pages', () => {
  it('lists active defects and filters by severity', async () => {
    const requests = mockApi(...common, route('GET', `${projectUrl}/defects`, () => json({ items: [summary], total: 1, limit: 200, offset: 0 })))
    renderAt(`/w/${WS}/projects/${PROJECT}/defects`)
    const user = userEvent.setup()

    expect(await screen.findByRole('link', { name: 'Coupon zeroes total' })).toBeDefined()
    expect(await screen.findByText('Ada')).toBeDefined()
    const first = new URL(requests.filter((r) => r.url.includes('/defects'))[0].url)
    expect(first.searchParams.getAll('status')).toEqual(['new', 'open', 'in_progress', 'fixed'])
    await user.selectOptions(screen.getByLabelText('Severity'), 'critical')
    await screen.findByRole('link', { name: 'Coupon zeroes total' })
    const last = new URL(requests.filter((r) => r.url.includes('/defects')).at(-1)?.url ?? '')
    expect(last.searchParams.get('severity')).toBe('critical')
  })

  it('reports a defect after a triage suggestion', async () => {
    const posted: unknown[] = []
    mockApi(
      ...common,
      route('POST', `${projectUrl}/defects/triage`, () =>
        json({ severity: 'critical', reasons: ["crash or hang ('crashes')"], duplicates: [{ id: 'x', key: 'DEF-9', title: 'App crashes at pay', status: 'open', score: 0.5 }] }),
      ),
      route('POST', `${projectUrl}/defects`, async (request) => {
        posted.push(await request.json())
        return json(defect({ severity: 'critical' }), 201)
      }),
      route('GET', defectUrl, () => json(defect({ severity: 'critical' }))),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/defects/new?result=r1`)
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Title'), 'App crashes on pay')
    await user.click(screen.getByRole('button', { name: 'Suggest severity and find duplicates' }))
    const hint = await screen.findByRole('status', { name: 'Triage suggestion' })
    expect(within(hint).getByRole('link', { name: 'DEF-9 App crashes at pay' })).toBeDefined()
    await user.click(within(hint).getByRole('button', { name: 'Use critical' }))
    await user.click(screen.getByRole('button', { name: 'Report defect' }))

    expect(await screen.findByRole('heading', { name: 'DEF-1 Coupon zeroes total', level: 1 })).toBeDefined()
    expect(posted[0]).toMatchObject({ title: 'App crashes on pay', severity: 'critical', test_result_id: 'r1', assignee_id: null })
  })

  it('moves a defect through the life cycle; rejecting needs a note', async () => {
    const moves: unknown[] = []
    mockApi(
      ...common,
      route('GET', defectUrl, () => json(defect())),
      route('POST', `${defectUrl}/transition`, async (request) => {
        const body = (await request.json()) as { to: string }
        moves.push(body)
        return json(defect({ status: 'fixed', fixed_in: '1.4.2', allowed_transitions: ['verified', 'open'] }))
      }),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/defects/${DEFECT}`)
    const user = userEvent.setup()

    const group = await screen.findByRole('group', { name: 'Move defect' })
    expect((within(group).getByRole('button', { name: 'Reject' }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(within(group).getByRole('button', { name: 'Accept' }))
    expect(await screen.findByRole('button', { name: 'Verify fix' })).toBeDefined()
    expect(screen.getByRole('button', { name: 'Reopen' })).toBeDefined()
    expect(screen.getByText(/fixed in 1.4.2/)).toBeDefined()
    expect(moves[0]).toEqual({ to: 'open', note: '', build: '' })
  })

  it('shows screenshots and log excerpts', async () => {
    const attachments = [
      { id: 'a1', kind: 'image', filename: 'shot.png', size_bytes: 2048, width: 4, height: 3, uploaded_by: me.id, created_at: '' },
      { id: 'a2', kind: 'log', filename: 'console.log', size_bytes: 20, width: null, height: null, uploaded_by: me.id, created_at: '' },
    ]
    mockApi(
      ...common,
      route('GET', defectUrl, () => json(defect({ attachments }))),
      route('GET', `${defectUrl}/attachments/a2`, () => new Response('TypeError: total', { status: 200 })),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/defects/${DEFECT}`)

    const img = await screen.findByRole('img', { name: 'Screenshot shot.png' })
    expect(img.getAttribute('src')).toBe(`${defectUrl}/attachments/a1`)
    expect(await screen.findByText('TypeError: total')).toBeDefined()
    expect(screen.getByText(/2 KB · 4×3/)).toBeDefined()
  })

  it('reviews drafts: suggested merge preselected, decisions sent together', async () => {
    const bodies: unknown[] = []
    const draft = (id: string, key: string, duplicate: string | null) => ({
      ...summary, id, key, title: `${key} draft`, status: 'draft', source: 'playwright', duplicate_of_id: duplicate,
    })
    mockApi(
      ...common,
      route('GET', `${projectUrl}/defects`, (request) => {
        const statuses = new URL(request.url).searchParams.getAll('status')
        return statuses[0] === 'draft'
          ? json({ items: [draft('d1', 'DEF-4', null), draft('d2', 'DEF-5', DEFECT)], total: 2, limit: 200, offset: 0 })
          : json({ items: [summary], total: 1, limit: 200, offset: 0 })
      }),
      route('POST', `${projectUrl}/defects/drafts/decision`, async (request) => {
        bodies.push(await request.json())
        return json({ approved: ['DEF-4'], rejected: [], merged: ['DEF-5'] })
      }),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/defects/drafts`)
    const user = userEvent.setup()

    const decision5 = (await screen.findByLabelText('Decision for DEF-5')) as HTMLSelectElement
    expect(decision5.value).toBe('merge')
    expect((await screen.findByLabelText('Merge DEF-5 into') as HTMLSelectElement).value).toBe(DEFECT)
    await user.click(screen.getByRole('button', { name: 'Submit decisions for 2 draft(s)' }))

    expect(await screen.findByRole('status', { name: 'Review result' })).toBeDefined()
    expect(bodies[0]).toEqual({
      items: [
        { id: 'd1', decision: 'approve', merge_into: null },
        { id: 'd2', decision: 'merge', merge_into: DEFECT },
      ],
    })
  })
})
