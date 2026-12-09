import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const inventory = {
  browsers: [
    { id: 'chrome', label: 'Google Chrome' },
    { id: 'msedge', label: 'Microsoft Edge' },
  ],
  devices: [],
}

describe('QA chat', () => {
  beforeEach(() => localStorage.clear())

  it('asks which browser to use, runs the job on the agent and continues', async () => {
    let turn = 0
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/agent`, () => json({ connected: true, inventory })),
      route('POST', `/api/v1/w/${WS}/chat`, () => {
        turn += 1
        return turn === 1
          ? json({
              text: 'Opening it.',
              tool: 'open_website',
              args: { url: 'https://example.com' },
              choices: inventory.browsers,
              confirm: false,
            })
          : json({ text: 'The page shows Example Domain.', args: {}, choices: [], confirm: false })
      }),
      route('POST', `/api/v1/w/${WS}/agent/jobs`, () => json({ id: 'j1', tool: 'open_website', status: 'queued' }, 201)),
      route('GET', `/api/v1/w/${WS}/agent/jobs/j1`, () =>
        json({ id: 'j1', tool: 'open_website', status: 'done', result: { location: 'https://example.com/', title: 'Example Domain' } }),
      ),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Message'), 'open example.com')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    await user.click(await screen.findByRole('button', { name: 'Microsoft Edge' }))
    expect(await screen.findByText('The page shows Example Domain.', {}, { timeout: 4000 })).toBeDefined()
    const job = requests.find((r) => r.method === 'POST' && r.url.endsWith('/agent/jobs'))!
    expect(await job.json()).toEqual({ tool: 'open_website', args: { url: 'https://example.com', target: 'msedge' } })
    const second = requests.filter((r) => r.method === 'POST' && r.url.endsWith('/chat'))[1]!
    const body = (await second.json()) as { messages: { role: string; content: string }[] }
    expect(body.messages.at(-1)?.content).toContain('[tool result] ok')
  })
})
