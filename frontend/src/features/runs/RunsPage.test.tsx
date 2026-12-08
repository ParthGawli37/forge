import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { act } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

/** A stand-in for the browser's EventSource that the test drives by hand. */
class FakeEventSource {
  static last: FakeEventSource | undefined
  closed = false
  listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>()
  url: string
  constructor(url: string) {
    this.url = url
    FakeEventSource.last = this
  }
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener])
  }
  close() {
    this.closed = true
  }
  emit(type: string, data: object) {
    for (const listener of this.listeners.get(type) ?? []) listener(new MessageEvent(type, { data: JSON.stringify(data) }))
  }
}

const RUN = '66666666-6666-4666-8666-666666666666'
const base = {
  id: RUN,
  task: 'boundary_test_cases',
  autonomy: 'supervised',
  title: 'Create boundary-value test cases for a numeric field',
  error: null,
  current_activity: null,
  control: null,
  created_at: '',
  updated_at: '',
  params: {},
}
const step = (ordinal: number, status: string, writes = false, summary: string | null = null) => ({
  ordinal, tool: `t${ordinal}`, why: '', writes, effect: writes ? 'write_reversible' : 'read', status, summary,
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
    const queued = {
      ...waiting,
      status: 'queued',
      current_activity: 'Approved, waiting to continue',
      approvals: [{ ...waiting.approvals[0], status: 'approved', decided_by: me.id }],
    }
    vi.stubGlobal('EventSource', FakeEventSource)
    let current: object = waiting
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/runs/${RUN}`, () => json(current)),
      route('POST', `/api/v1/w/${WS}/runs/${RUN}/approve`, () => {
        current = queued
        return json(queued)
      }),
    )
    renderAt(`/w/${WS}/runs/${RUN}`)
    expect(await screen.findByText('cases: 6 item(s)', { exact: false })).toBeDefined()
    expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Waiting for your approval')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Approve' }))
    // Approving queues the run; the worker runs the write and the live stream says so.
    expect((await screen.findByRole('status', { name: 'Run status' })).textContent).toBe('Queued')
    expect(screen.getByText('Approved, waiting to continue', { exact: false })).toBeDefined()
    const stream = FakeEventSource.last
    expect(stream?.url).toBe(`/api/v1/w/${WS}/runs/${RUN}/events`)
    current = done
    act(() => stream?.emit('run', { status: 'succeeded', current_activity: null, steps_done: 2, steps_total: 2 }))
    expect(await screen.findByText('Created 6 draft test cases', { exact: false })).toBeDefined()
    expect(stream?.closed).toBe(true)
    expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Done')
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(requests.some((r) => r.method === 'POST' && r.url.endsWith('/approve'))).toBe(true)
  })

  it('refreshes the workspace when the run finishes, even if the stream never says so', async () => {
    const queued = {
      ...base,
      status: 'queued',
      steps: [step(0, 'succeeded'), step(1, 'pending', true)],
      approvals: [],
      audit: [],
    }
    const done = {
      ...queued,
      status: 'succeeded',
      steps: [step(0, 'succeeded'), step(1, 'succeeded', true, 'Created 6 draft test cases')],
    }
    vi.stubGlobal('EventSource', FakeEventSource)
    let current: object = queued
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/runs/${RUN}`, () => json(current)),
    )
    const { queryClient } = renderAt(`/w/${WS}/runs/${RUN}`)
    // A list cached before the run wrote to it (an empty test-case list, say).
    queryClient.setQueryData(['w', WS, 'cached-before-the-run'], [])
    expect((await screen.findByRole('status', { name: 'Run status' })).textContent).toBe('Queued')
    const stream = FakeEventSource.last
    current = done
    // The page learns the run finished from an audit event; the stream's final "run" event is lost.
    act(() => stream?.emit('audit', { action: 'step.succeeded' }))
    expect(await screen.findByText('Created 6 draft test cases', { exact: false })).toBeDefined()
    expect(stream?.closed).toBe(true)
    expect(queryClient.getQueryState(['w', WS, 'cached-before-the-run'])?.isInvalidated).toBe(true)
  })

  const running = {
    ...base,
    status: 'running',
    current_activity: 'Design boundary-value test cases (step 2 of 3)',
    steps: [step(0, 'succeeded', false, 'Found project Checkout'), step(1, 'pending'), step(2, 'pending', true)],
    approvals: [],
    audit: [],
  }
  /** Serves the run, and each control answers with the next state. Returns the POSTed actions. */
  function serve(start: object, answers: Record<string, object>) {
    let current = start
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/runs`, () => json([])),
      route('GET', `/api/v1/w/${WS}/runs/${RUN}`, () => json(current)),
      ...Object.entries(answers).map(([action, next]) =>
        route('POST', `/api/v1/w/${WS}/runs/${RUN}/${action}`, () => {
          current = next
          return json(next)
        }),
      ),
    )
    return () => requests.filter((r) => r.method === 'POST').map((r) => new URL(r.url).pathname.split('/').pop())
  }

  it('shows progress and asks a running run to pause after its step', async () => {
    const posted = serve(running, { pause: { ...running, control: 'pause' } })
    renderAt(`/w/${WS}/runs/${RUN}`)
    expect(await screen.findByText('1 of 3 steps', { exact: false })).toBeDefined()
    expect(screen.getByText('step 2 of 3', { exact: false })).toBeDefined()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Pause' }))
    expect(await screen.findByText('pausing after this step', { exact: false })).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Pause' })).toBeNull()
    expect(posted()).toEqual(['pause'])
  })

  it('resumes a paused run and can cancel it', async () => {
    const paused = { ...running, status: 'paused', current_activity: 'Paused' }
    const posted = serve(paused, {
      resume: { ...running, status: 'queued', current_activity: 'Waiting to continue' },
      cancel: { ...running, status: 'cancelled', current_activity: null },
    })
    const user = userEvent.setup()
    renderAt(`/w/${WS}/runs/${RUN}`)
    await user.click(await screen.findByRole('button', { name: 'Resume' }))
    expect(await screen.findByText('Waiting to continue', { exact: false })).toBeDefined()
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect((await screen.findByRole('status', { name: 'Run status' })).textContent).toBe('Cancelled')
    expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
    expect(posted()).toEqual(['resume', 'cancel'])
  })

  it('retries a failed run from the failed step', async () => {
    const failed = { ...running, status: 'failed', error: 'There is no project called "X" here.', current_activity: null }
    const posted = serve(failed, { retry: { ...running, status: 'queued', current_activity: 'Waiting to retry' } })
    renderAt(`/w/${WS}/runs/${RUN}`)
    expect(await screen.findByText('There is no project called', { exact: false })).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Retry from the failed step' }))
    expect((await screen.findByRole('status', { name: 'Run status' })).textContent).toBe('Queued')
    expect(posted()).toEqual(['retry'])
  })
})

describe('starting a run', () => {
  const project = { id: 'p1', name: 'Checkout' }
  function serve(cap: string, role = 'owner') {
    const who = { ...me, workspaces: [{ ...me.workspaces[0], role, max_autonomy: cap }] }
    return mockApi(
      route('GET', '/api/v1/auth/me', () => json(who)),
      route('GET', `/api/v1/w/${WS}/runs`, () => json([])),
      route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [project], total: 1 })),
      route('POST', `/api/v1/w/${WS}/runs`, () => json({ ...base, status: 'queued', steps: [], approvals: [], audit: [] }, 201)),
      route('GET', `/api/v1/w/${WS}/runs/${RUN}`, () => json({ ...base, status: 'queued', steps: [], approvals: [], audit: [] })),
      route('PATCH', `/api/v1/w/${WS}`, () => json({ ...who.workspaces[0], max_autonomy: 'autonomous' })),
    )
  }

  it('offers only the levels the workspace allows and sends the chosen one', async () => {
    vi.stubGlobal('EventSource', FakeEventSource)
    const requests = serve('supervised', 'member')
    const user = userEvent.setup()
    renderAt(`/w/${WS}/runs`)
    const autonomous = await screen.findByRole('radio', { name: /Autonomous/ })
    expect((autonomous as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByText('A workspace owner can allow this.', { exact: false })).toBeDefined()
    expect((screen.getByRole('radio', { name: /Supervised/ }) as HTMLInputElement).checked).toBe(true)
    expect(screen.queryByRole('combobox', { name: /Workspace limit/ })).toBeNull() // members cannot change it
    await user.click(screen.getByRole('radio', { name: /Assist/ }))
    await screen.findByRole('option', { name: 'Checkout' })
    await user.click(screen.getByRole('button', { name: 'Plan run' }))
    await screen.findByRole('status', { name: 'Run status' })
    const post = requests.find((r) => r.method === 'POST')
    expect((await post?.json())?.autonomy).toBe('assist')
  })

  it('lets an owner raise the workspace limit', async () => {
    const requests = serve('supervised')
    renderAt(`/w/${WS}/runs`)
    const limit = await screen.findByRole('combobox', { name: /Workspace limit/ })
    await userEvent.setup().selectOptions(limit, 'autonomous')
    await vi.waitFor(() => expect(requests.some((r) => r.method === 'PATCH')).toBe(true))
    const patch = requests.find((r) => r.method === 'PATCH')
    expect(await patch?.json()).toEqual({ max_autonomy: 'autonomous' })
  })
})
