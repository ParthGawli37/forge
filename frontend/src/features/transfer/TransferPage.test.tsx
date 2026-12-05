import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const base = `/api/v1/w/${WS}/projects/${PROJECT}`
const preview = (mapping: Record<string, number | null>, blocking = false) => ({
  filename: 'cases.csv',
  sheet: null,
  headers: ['Name', 'Steps'],
  sample_rows: [['Login', 'Open']],
  fields: ['title', 'preconditions', 'steps', 'expected', 'priority', 'status', 'suite'],
  mapping,
  total_cases: 1,
  total_steps: 1,
  cases: [{ row: 2, title: 'Login', preconditions: '', steps: [{ action: 'Open', expected: '' }], priority: 'medium', status: 'draft', suite: '' }],
  issues: blocking ? [{ row: 3, message: 'Steps without a test case above them.', blocking: true }] : [],
  new_suites: [],
  existing_suites: [],
  can_import: !blocking,
})

describe('import and export page', () => {
  it('previews, remaps and imports, and links the export', async () => {
    const mappings: (string | null)[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', base, () => json({ id: PROJECT, name: 'Checkout', description: '', created_at: '', updated_at: '' })),
      route('POST', `${base}/imports/preview`, async (request) => {
        const data = await request.formData()
        const mapping = data.get('mapping') as string | null
        mappings.push(mapping)
        return json(mapping ? preview(JSON.parse(mapping) as Record<string, number | null>) : preview({ title: null }, true))
      }),
      route('POST', `${base}/imports`, () => json({ created: 1, suites_created: 0 }, 201)),
    )
    renderAt(`/w/${WS}/projects/${PROJECT}/transfer`)
    const user = userEvent.setup()

    const link = await screen.findByRole('link', { name: 'Download' })
    expect(link.getAttribute('href')).toContain(`${base}/export?format=xlsx`)
    await user.selectOptions(screen.getByLabelText('Format'), 'pdf')
    await user.selectOptions(screen.getByLabelText('Which cases'), 'ready')
    expect(link.getAttribute('href')).toMatch(/format=pdf.*status=ready/)

    const file = new File(['Name,Steps\nLogin,Open\n'], 'cases.csv', { type: 'text/csv' })
    await user.upload(screen.getByLabelText('Spreadsheet file'), file)
    expect(await screen.findByRole('alert')).toBeDefined()
    const importButton = screen.getByRole('button', { name: 'Import 1 test case' })
    expect((importButton as HTMLButtonElement).disabled).toBe(true)

    await user.selectOptions(screen.getByLabelText('Title (required)'), 'Name')
    expect(await screen.findByRole('rowheader', { name: 'Login' })).toBeDefined()
    expect(mappings.at(-1)).toContain('"title":0')
    await user.click(screen.getByRole('button', { name: 'Import 1 test case' }))
    expect(await screen.findByText('Imported 1 test case', { exact: false })).toBeDefined()
    const commit = requests.find((r) => new URL(r.url).pathname === `${base}/imports`)
    expect(commit?.headers.get('content-type')).toMatch(/^multipart\/form-data; boundary=/)
    expect(commit?.headers.get('x-forge-csrf')).toBe('1')
  })
})
