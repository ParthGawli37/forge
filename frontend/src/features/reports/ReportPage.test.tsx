import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const report = {
  project_id: PROJECT, project_name: 'Checkout', generated_at: '2026-12-05T10:00:00Z', open_runs: 1,
  cases: { active: 4, ready: 3, draft: 1, complete: 2, readiness: 0.75, by_priority: { critical: 1, high: 1, medium: 1, low: 1 },
    never_executed_ready: 1, last_results: { failed: 1, not_run: 2, passed: 1 } },
  trend: [
    { name: 'Nightly', source: 'playwright', finished: '2026-12-04T10:00:00Z', pass_rate: 0.6667, executed: 14, failed: 4 },
    { name: 'R2', source: 'manual', finished: '2026-12-05T09:00:00Z', pass_rate: 0.5, executed: 2, failed: 1 },
  ],
  defects: { total: 1, active: 1, active_by_severity: { critical: 1, major: 0, minor: 0, trivial: 0 }, by_status: { new: 1 },
    weekly: [{ week_start: '2026-11-30', opened: 1, closed: 0 }], median_days_to_close: null, reopened: 0, resolved: 0, reopen_rate: null },
  flaky: [{ title: 'login works', browser: 'webkit', score: 64, verdict: 'flaky', reasons: [] }],
  insights: [
    { level: 'warning', text: '1 critical defect(s) still open.', reasons: ['severity = critical'] },
    { level: 'info', text: '1 ready case(s) have never been run.', reasons: [] },
  ],
}  // fmt: skip

describe('project report', () => {
  it('shows findings, numbers, trend and downloads from the server report', async () => {
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/report`, () => json(report)),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/report`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Report: Checkout' })).toBeDefined()
    const findings = screen.getByRole('region', { name: 'Findings' })
    expect(within(findings).getByText('1 critical defect(s) still open.')).toBeDefined()
    expect(within(findings).getByText('Needs attention:')).toBeDefined()
    expect(screen.getByText('3 (75%)')).toBeDefined()
    const trend = screen.getByRole('region', { name: 'Pass rate in the latest completed runs' })
    expect(within(trend).getAllByRole('row')).toHaveLength(3)
    expect(within(trend).getByRole('meter', { name: 'R2 pass rate' })).toBeDefined()
    expect(screen.getByText('login works (webkit): flaky, score 64 of 100')).toBeDefined()
    expect(screen.getByRole('link', { name: 'Open the flaky test radar' }).getAttribute('href')).toBe(
      `/w/${WS}/projects/${PROJECT}/flaky`,
    )
    const pdf = screen.getByRole('link', { name: 'PDF' })
    expect(pdf.getAttribute('href')).toContain(`/projects/${PROJECT}/report/export?format=pdf`)
    const sent = requests.find((r) => r.url.includes('/report'))
    expect(new URL(sent?.url ?? '').searchParams.get('tz')).toBeTruthy()
  })
})
