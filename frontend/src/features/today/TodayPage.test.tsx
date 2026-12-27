import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, OTHER_WS, renderAt, route, WS } from '../../test/utils'
import { periodRange } from './period'

const SOURCE = { id: 's1', kind: 'github', name: 'acme/shop', status: 'ok', last_error: null, checked_until: '2026-12-27T10:00:00Z' }
const item = (id: string, over: object) => ({
  id, source_id: 's1', kind: 'pull', action: 'opened', title: 'Fix login', body: '', author: 'asha',
  url: 'https://github.com/acme/shop/pull/214', topic: '#214', reason: '', occurred_at: '2026-12-27T09:00:00Z', ...over,
})
const asked = item('i1', { action: 'review requested', reason: 'Your review is requested' })
const LINE = { id: 'l1', title: 'Review PR #214: Fix login', due_at: null, done_at: null, created_at: '2026-12-27T09:00:00Z', item: asked }
const TODAY = {
  github: 'ready',
  sources: [SOURCE],
  checklist: [LINE],
  items: [
    item('i3', { kind: 'commit', action: 'pushed', title: 'Tidy styles', topic: '' }),
    asked,
    item('i2', { kind: 'comment', action: 'commented', title: 'Comment on #214', body: 'please retest' }),
  ],
  total_items: 3,
}
const url = `/api/v1/w/${WS}/monitor`
const setup = (page: () => object, ...more: ReturnType<typeof route>[]) =>
  mockApi(route('GET', '/api/v1/auth/me', () => json(me)), route('GET', url, () => json(page())), ...more)

describe('Today', () => {
  it('shows what needs you with its source, and groups related activity in the original words', async () => {
    setup(() => TODAY)
    renderAt(`/w/${WS}`)
    expect(await screen.findByText('1 thing needs you.')).toBeDefined()
    expect(screen.getByText(/Your review is requested · from asha/)).toBeDefined()
    const topic = screen.getByRole('heading', { name: /#214 Fix login/ }).closest('article')!
    expect(within(topic).getByText('please retest')).toBeDefined()
    expect(within(topic).getByText('On your checklist')).toBeDefined()
    expect(within(topic).queryByText(/Tidy styles/)).toBeNull()
    expect(screen.getByText('1 commit · 1 comment')).toBeDefined()
  })

  it('ticks a line off', async () => {
    let done = false
    const requests = setup(
      () => ({ ...TODAY, checklist: [{ ...LINE, done_at: done ? '2026-12-27T11:00:00Z' : null }] }),
      route('PATCH', `${url}/checklist/l1`, () => {
        done = true
        return json({ ...LINE, done_at: '2026-12-27T11:00:00Z' })
      }),
    )
    renderAt(`/w/${WS}`)
    await userEvent.setup().click(await screen.findByRole('checkbox', { name: /Review PR #214/ }))
    expect(await screen.findByText('Done (1)')).toBeDefined()
    expect(await requests.find((r) => r.method === 'PATCH')!.json()).toEqual({ done: true })
  })

  it('says plainly when a check failed instead of looking quiet', async () => {
    setup(() => ({ ...TODAY, items: [], total_items: 0, checklist: [], sources: [{ ...SOURCE, status: 'error', last_error: 'GitHub refused the token.' }] }))
    renderAt(`/w/${WS}`)
    expect(await screen.findByText(/GitHub refused the token\./)).toBeDefined()
    expect(screen.getByText(/has not been able to check everything/)).toBeDefined()
  })

  it('explains the token when it is missing', async () => {
    setup(() => ({ ...TODAY, github: 'needs_token' }))
    renderAt(`/w/${WS}`)
    expect(await screen.findByRole('link', { name: 'Create a fine-grained token' })).toBeDefined()
    expect(screen.getByRole('button', { name: 'Check now' })).toHaveProperty('disabled', true)
  })

  it('does not ask the server for the feed when the person is a member', async () => {
    const requests = mockApi(route('GET', '/api/v1/auth/me', () => json(me)))
    renderAt(`/w/${OTHER_WS}`)
    expect(await screen.findByText(/belongs to the workspace owner/)).toBeDefined()
    await waitFor(() => expect(requests.some((r) => r.url.includes('/monitor'))).toBe(false))
  })
})

it('periods start at local midnight', () => {
  const now = new Date(2026, 11, 27, 15, 30)
  const day = (d: number) => new Date(2026, 11, d).toISOString()
  expect(periodRange('today', now)).toEqual({ since: day(27), until: day(28) })
  expect(periodRange('yesterday', now)).toEqual({ since: day(26), until: day(27) })
  expect(periodRange('week', now)).toEqual({ since: day(21), until: day(28) })
})
