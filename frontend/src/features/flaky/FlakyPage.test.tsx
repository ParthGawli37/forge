import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const CASE = '55555555-5555-4555-8555-555555555555'
const RUN = '66666666-6666-4666-8666-666666666666'
const point = (outcome: string, i: number) => ({
  run_id: RUN, run_name: `R${i + 1}`, build: i === 0 ? '1.4.2' : '', at: `2026-12-0${i + 1}T10:00:00Z`, outcome,
})
const finding = (over: Record<string, unknown>) => ({
  key: 'case:x', title: 'Login', browser: '', location: '', test_case_id: null, score: 100, verdict: 'flaky',
  confidence: 'low', executions: 4, passes: 2, failures: 2, retried_passes: 0, transitions: 3, conflicting_builds: 0,
  signals: { retry: 0, same_build: 0, flip: 1 }, reasons: ['Outcome changed 3 times in 4 runs.'], hints: [],
  recommendation: { action: 'quarantine', text: 'Take it out of the release gate for now.' },
  timeline: ['passed', 'failed', 'passed', 'failed'].map(point), last_at: '2026-12-04T10:00:00Z', ...over,
})
const body = {
  project_id: PROJECT, analysed: 6,
  counts: { flaky: 2, suspect: 0, failing: 1, stable: 2, insufficient: 1 },
  rules: { window: 30, min_executions: 3, flaky_score: 40, suspect_score: 15 },
  findings: [
    finding({ key: 'case:login', test_case_id: CASE }),
    finding({
      key: 'ext:a|webkit', title: 'Checkout > shows a receipt', browser: 'webkit', score: 50, executions: 2,
      passes: 2, failures: 0, retried_passes: 1, transitions: 0, signals: { retry: 0.5, same_build: 0, flip: 0 },
      reasons: ['Passed only on a retry in 1 of 2 runs.'], hints: ['It passes when retried: the first attempt races something.'],
      recommendation: { action: 'investigate', text: 'Confirm it.' }, timeline: ['passed', 'retried'].map(point),
    }),
    finding({
      key: 'case:refund', title: 'Refund', verdict: 'failing', score: 0, signals: { retry: 0, same_build: 0, flip: 0 },
      reasons: ['Failed 4 of 4 runs, including the latest.'], recommendation: { action: 'fix', text: 'Fix it.' },
      timeline: ['failed', 'failed', 'failed', 'failed'].map(point),
    }),
  ],
}  // fmt: skip
const empty = {
  ...body, analysed: 0, counts: { flaky: 0, suspect: 0, failing: 0, stable: 0, insufficient: 0 }, findings: [],
}  // fmt: skip

const radar = (data: unknown) =>
  mockApi(
    route('GET', '/api/v1/auth/me', () => json(me)),
    route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/flaky-tests`, () => json(data)),
  )

describe('flaky test radar', () => {
  it('shows counts, scored findings with evidence, causes and next steps', async () => {
    radar(body)
    renderAt(`/w/${WS}/projects/${PROJECT}/flaky`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Flaky test radar' })).toBeDefined()
    expect(await screen.findByText('of 6 tests analysed')).toBeDefined()
    const cards = screen.getAllByRole('listitem').filter((li) => li.classList.contains('flaky-card'))
    expect(cards).toHaveLength(3)
    const login = within(cards[0]!)
    expect(login.getByRole('link', { name: 'Login' }).getAttribute('href')).toBe(
      `/w/${WS}/projects/${PROJECT}/cases/${CASE}`,
    )
    expect(login.getByRole('meter', { name: 'Login flakiness score' }).getAttribute('aria-valuenow')).toBe('100')
    expect(login.getByText('Outcome changed 3 times in 4 runs.')).toBeDefined()
    expect(login.getByText('Results, oldest first: passed, failed, passed, failed', { exact: false })).toBeDefined()
    expect(login.getByText('Quarantine and fix:')).toBeDefined()
    const receipt = within(cards[1]!)
    expect(receipt.getByText('webkit')).toBeDefined()
    expect(receipt.getByText('Likely causes')).toBeDefined()
    expect(receipt.getByText(/passed, passed on retry$/)).toBeDefined()
    expect(within(cards[2]!).getByText('Failing, not flaky')).toBeDefined()
  })

  it('filters by verdict', async () => {
    radar(body)
    renderAt(`/w/${WS}/projects/${PROJECT}/flaky`)
    await userEvent.click(await screen.findByRole('button', { name: 'Failing' }))

    expect(screen.getByRole('button', { name: 'Failing' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.queryByRole('heading', { name: 'Login' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Refund' })).toBeDefined()
  })

  it('explains how to build history when nothing has run yet', async () => {
    radar(empty)
    renderAt(`/w/${WS}/projects/${PROJECT}/flaky`)

    const link = await screen.findByRole('link', { name: 'Run tests or import a Playwright report' })
    expect(link.getAttribute('href')).toBe(`/w/${WS}/projects/${PROJECT}/test-runs`)
  })

  it('celebrates a steady project', async () => {
    radar({ ...empty, analysed: 4, counts: { ...empty.counts, stable: 4 } })
    renderAt(`/w/${WS}/projects/${PROJECT}/flaky`)

    const note = await screen.findByText('No flaky, suspect or failing tests across 4 analysed. Nice and steady.')
    expect(note.getAttribute('role')).toBe('status')
  })
})
