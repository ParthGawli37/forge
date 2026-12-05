import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const base = `/api/v1/w/${WS}/learning`
const summary = {
  id: 'playwright-timeout', title: 'Read a failed Playwright run', skill: 'Automation triage', level: 'beginner',
  summary: 'Decide what a timeout really means.', attempts: 0, best_score: null, passed: false,
}
const mission = {
  ...summary, scenario: 'The checkout test timed out.', task: 'Classify the failure.', hints: ['Read the call log'],
  article: 'playwright-failures', form: 'playwright', data: {}, best_attempt: null,
}
const common = [route('GET', '/api/v1/auth/me', () => json(me))]

describe('learning lab', () => {
  it('lists missions with skill progress', async () => {
    mockApi(
      ...common,
      route('GET', `${base}/missions`, () => json([summary, { ...summary, id: 'boundary-quantity', title: 'Boundaries', passed: true, attempts: 1, best_score: 90 }])),
      route('GET', `${base}/progress`, () =>
        json({ missions_passed: 1, missions_total: 6, skills: [{ skill: 'Test design', level: 90, passed: 1, total: 3 }] }),
      ),
    )
    renderAt(`/w/${WS}/learn`)
    expect(await screen.findByRole('heading', { name: 'Your skills: 1 of 6 missions passed' })).toBeDefined()
    expect(screen.getByRole('meter')).toBeDefined()
    expect(screen.getByRole('link', { name: 'Read a failed Playwright run' })).toBeDefined()
    expect(screen.getByText(/· passed/)).toBeDefined()
  })

  it('submits an answer and shows graded feedback with XP', async () => {
    const posted: unknown[] = []
    mockApi(
      ...common,
      route('GET', `${base}/missions/playwright-timeout`, () => json(mission)),
      route('POST', `${base}/missions/playwright-timeout/attempts`, async (request) => {
        posted.push(await request.json())
        return json(
          {
            id: 'a1', answers: {}, created_at: '', score: 100, passed: true, pass_mark: 70, xp_awarded: 25,
            criteria: [{ name: 'Failure kind', points: 30, max_points: 30, feedback: 'Right: it is a timeout.' }],
          },
          201,
        )
      }),
    )
    renderAt(`/w/${WS}/learn/playwright-timeout`)
    const user = userEvent.setup()
    const submit = await screen.findByRole('button', { name: 'Check my answer' })
    expect((submit as HTMLButtonElement).disabled).toBe(true)
    await user.click(screen.getByLabelText('Timeout'))
    await user.click(screen.getByLabelText('The button’s selector changed'))
    await user.click(screen.getByLabelText('Update the locator in the test'))
    await user.click(submit)
    const result = await screen.findByRole('status', { name: 'Result' })
    expect(within(result).getByText('+25 XP')).toBeDefined()
    expect(within(result).getByRole('heading', { name: 'Passed: 100%' })).toBeDefined()
    expect(posted).toEqual([{ answers: { kind: 'timeout', cause: 'selector_changed', next_step: 'update_locator' } }])
  })
})
