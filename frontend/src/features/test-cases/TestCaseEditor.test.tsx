import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const page = { items: [], total: 0, limit: 50, offset: 0 }

describe('test case editor', () => {
  it('creates a case with ordered, non-empty steps', async () => {
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/suites`, () => json([])),
      route('POST', `/api/v1/w/${WS}/projects/${PROJECT}/test-cases`, () => json({}, 201)),
      route('GET', `/api/v1/w/${WS}/projects/${PROJECT}`, () =>
        json({ id: PROJECT, name: 'Web', description: '', created_at: '', updated_at: '' }),
      ),
      route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/test-cases`, () => json(page)),
    )
    const { router } = renderAt(`/w/${WS}/projects/${PROJECT}/cases/new`)
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Title'), 'Login works')
    await user.type(screen.getByLabelText('Step 1 action'), 'Open login')
    await user.click(screen.getByRole('button', { name: 'Add step' }))
    await user.type(screen.getByLabelText('Step 2 action'), 'Submit form')
    await user.type(screen.getByLabelText('Step 2 expected result'), 'Dashboard shows')
    await user.click(screen.getByRole('button', { name: 'Add step' })) // left blank: dropped
    await user.click(screen.getByRole('button', { name: 'Move step 2 up' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() =>
      expect(router.state.location.pathname).toBe(`/w/${WS}/projects/${PROJECT}`),
    )
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({
      title: 'Login works',
      preconditions: '',
      priority: 'medium',
      status: 'draft',
      suite_id: null,
      steps: [
        { action: 'Submit form', expected: 'Dashboard shows' },
        { action: 'Open login', expected: '' },
      ],
    })
  })
})
