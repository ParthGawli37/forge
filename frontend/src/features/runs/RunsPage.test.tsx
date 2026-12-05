import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const RUN = '66666666-6666-4666-8666-666666666666'
const base = {
  id: RUN,
  task: 'boundary_test_cases',
  title: 'Create boundary-value test cases for a numeric field',
  error: null,
  created_at: '',
  updated_at: '',
  params: {},
}
const step = (ordinal: number, status: string, writes = false, summary: string | null = null) => ({
  ordinal, tool: `t${ordinal}`, why: '', writes, status, summary,
})

describe('run page', () => {
  it('shows the pending write and approves it', async () => {
    const waiting = {
          ...base,
          status: 'awaiting_approval',
          steps: [step(0, 'succeeded', false, 'Found project Checkout'), step(1, 'awaiting_approval', true)],
          approvals: [{ id: 'a', preview: 'Save these as draft test cases\ncases: 6 item(s)', status: 'pending', decided_by: null, decided_at: null }],
          audit: [{ action: 'run.started', actor_id: null, details: {}, created_at: '2026-12-05T17:00:00Z' }],
    }
    const done = {
          ...base,
          status: 'succeeded',
          steps: [step(0, 'succeeded', false, 'Found project Checkout'), step(1, 'succeeded', true, 'Created 6 draft test cases')],
          approvals: [{ id: 'a', preview: '', status: 'approved', decided_by: me.id, decided_at: '' }],
          audit: [],
    }
    let current: object = waiting
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/runs/${RUN}`, () => json(current)),
      route('POST', `/api/v1/w/${WS}/runs/${RUN}/approve`, () => {
        current = done
        return json(done)
      }),
    )
    renderAt(`/w/${WS}/runs/${RUN}`)
    expect(await screen.findByText('cases: 6 item(s)', { exact: false })).toBeDefined()
    expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Waiting for your approval')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Created 6 draft test cases', { exact: false })).toBeDefined()
    expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Done')
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(requests.some((r) => r.method === 'POST' && r.url.endsWith('/approve'))).toBe(true)
  })
})
