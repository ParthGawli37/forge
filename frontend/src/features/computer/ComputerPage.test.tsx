import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const setup = (agent: unknown, token: Response) => {
  mockApi(
    route('GET', '/api/v1/auth/me', () => json(me)),
    route('GET', `/api/v1/w/${WS}/agent`, () => json(agent)),
    route('GET', `/api/v1/w/${WS}/agent/token`, () => token),
  )
  renderAt(`/w/${WS}/computer`)
}

describe('Your PC', () => {
  it('shows what the connected helper found and the command to pair', async () => {
    setup(
      { connected: true, inventory: { browsers: [{ id: 'chrome', label: 'Google Chrome' }], devices: [] } },
      json({ token: 'fga1.x', command: 'forge-agent connect --server http://localhost --token fga1.x' }),
    )
    expect(await screen.findByText(/found Google Chrome/)).toBeDefined()
    expect(await screen.findByText(/forge-agent connect --server/)).toBeDefined()
  })

  it('tells a member why there is no command', async () => {
    setup(
      { connected: false, inventory: {} },
      json({ error: { code: 'forbidden', message: 'Only workspace owners can connect a computer.' } }, 403),
    )
    expect(await screen.findByText('Not connected')).toBeDefined()
    expect(await screen.findByText('Only workspace owners can connect a computer.')).toBeDefined()
  })
})
