import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'
import { formatMinutes, localDate } from './time'

const progress = {
  xp: 65,
  level: 2,
  rank: 'Bug Spotter',
  level_xp: 50,
  next_level_xp: 200,
  streak: 3,
  earned: ['launch'],
  achievements: [
    { id: 'launch', title: 'Mission launched', detail: 'Create your first project.', earned: true, current: 1, target: 1 },
    { id: 'ready-5', title: 'Ready for launch', detail: 'Get 5 test cases ready to run.', earned: false, current: 1, target: 5 },
  ],
  stats: {},
}
const day = (d: string, xp = 0, minutes = 0) => ({ day: d, events: xp ? 1 : 0, xp, minutes, by_kind: {} })

describe('activity page', () => {
  it('shows progress, the timeline and the summary, and logs time', async () => {
    let entries: object[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/progress`, () => json(progress)),
      route('GET', `/api/v1/w/${WS}/members`, () =>
        json([{ user_id: me.id, display_name: 'Ada', email: me.email, role: 'owner' }]),
      ),
      route('GET', `/api/v1/w/${WS}/projects`, () =>
        json({ items: [{ id: PROJECT, name: 'Checkout' }], total: 1, limit: 50, offset: 0 }),
      ),
      route('GET', `/api/v1/w/${WS}/activity`, () =>
        json([
          {
            id: 'e1', seq: 1, user_id: me.id, kind: 'case.ready', title: 'Marked ready: Pay by card',
            subject_type: 'tf_test_case', subject_id: 'c', project_id: PROJECT, xp: 30,
            occurred_at: '2026-12-05T10:00:00Z',
          },
        ]),
      ),
      route('GET', `/api/v1/w/${WS}/activity/summary`, () =>
        json({
          start: '2026-11-29', end: '2026-12-05', time_zone: 'UTC',
          days: [day('2026-12-04', 0, 45), day('2026-12-05', 30)],
          total_events: 1, total_xp: 30, total_minutes: 45,
        }),
      ),
      route('GET', `/api/v1/w/${WS}/time-entries/categories`, () => json(['test design', 'review'])),
      route('GET', `/api/v1/w/${WS}/time-entries`, () => json(entries)),
      route('POST', `/api/v1/w/${WS}/time-entries`, async (request) => {
        const body = (await request.json()) as { minutes: number; category: string; day: string }
        entries = [{ id: 't1', note: '', project_id: null, created_at: '', ...body }]
        return json(entries[0], 201)
      }),
    )
    renderAt(`/w/${WS}/activity`)

    expect(await screen.findByText('Level 2')).toBeDefined()
    expect(screen.getByText('135 XP to level 3', { exact: false })).toBeDefined()
    const badges = screen.getByRole('list', { name: 'Achievements' })
    expect(within(badges).getByText('1 of 5', { exact: false })).toBeDefined()
    const timeline = await screen.findByRole('list', { name: 'Timeline' })
    expect(within(timeline).getByText('Marked ready: Pay by card', { exact: false })).toBeDefined()
    expect(within(timeline).getByText('+30 XP')).toBeDefined()
    expect(within(timeline).getByText('Checkout', { exact: false })).toBeDefined()
    expect(await screen.findByText('45 min logged', { exact: false })).toBeDefined()

    const user = userEvent.setup()
    await screen.findByRole('option', { name: 'review' })
    await user.clear(screen.getByLabelText(/Minutes/))
    await user.type(screen.getByLabelText(/Minutes/), '90')
    await user.click(screen.getByRole('button', { name: 'Log time' }))
    const log = await screen.findByRole('list', { name: 'Your time log' })
    expect(await within(log).findByText('1 h 30 min', { exact: false })).toBeDefined()
    const post = requests.find((r) => r.method === 'POST')
    expect(await post?.json()).toMatchObject({ minutes: 90, category: 'test design', project_id: null })
    const progressCall = requests.find((r) => new URL(r.url).pathname.endsWith('/progress'))
    expect(new URL(progressCall?.url ?? '').searchParams.get('tz')).toBeTruthy()
  })
})

describe('helpers', () => {
  it('formats minutes and local dates', () => {
    expect([formatMinutes(5), formatMinutes(60), formatMinutes(135)]).toEqual(['5 min', '1 h', '2 h 15 min'])
    expect(localDate(new Date(2026, 0, 9))).toBe('2026-01-09')
  })
})
