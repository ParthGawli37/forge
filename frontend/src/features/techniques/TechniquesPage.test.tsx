import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'
import { parseParameters } from './parameters'

describe('test design page', () => {
  it('generates boundary values and pairwise rows from the API', async () => {
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('POST', '/api/v1/techniques/boundaries', () =>
        json([
          { value: '0', valid: false, reason: 'just below the minimum' },
          { value: '1', valid: true, reason: 'the minimum' },
        ]),
      ),
      route('POST', '/api/v1/techniques/pairwise', () =>
        json({ parameters: ['browser', 'os'], rows: [['chrome', 'mac']], all_combinations: 1 }),
      ),
    )
    renderAt(`/w/${WS}/design`)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Generate boundaries' }))
    expect(await screen.findByText('just below the minimum', { exact: false })).toBeDefined()
    const bva = requests.find((r) => r.url.endsWith('/boundaries'))!
    expect(await bva.json()).toEqual({ min: '1', max: '100', step: '1', three_point: true })

    await user.click(screen.getByRole('button', { name: 'Generate combinations' }))
    expect(await screen.findByText('1 rows cover every pair (all combinations: 1).')).toBeDefined()
    const pw = requests.find((r) => r.url.endsWith('/pairwise'))!
    expect((await pw.json()).parameters.browser).toEqual(['chrome', 'firefox', 'safari'])
  })
})

describe('parameter parsing', () => {
  it('reads name: values lines and skips junk', () => {
    expect(parseParameters('a: 1, 2\n\njunk\nb:x,')).toEqual({ a: ['1', '2'], b: ['x'] })
  })
})
