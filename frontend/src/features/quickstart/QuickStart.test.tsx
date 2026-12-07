import { createEvent, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const NEW = '55555555-5555-4555-8555-555555555555'
const project = { id: PROJECT, name: 'Checkout', description: '', created_at: '', updated_at: '' }
const page = (items: unknown[]) => json({ items, total: items.length, limit: 50, offset: 0 })
const preview = {
  filename: 'login_smoke.csv', sheet: null, headers: ['Title'], sample_rows: [['Login']],
  fields: ['title'], mapping: { title: 0 }, total_cases: 1, total_steps: 0,
  cases: [{ row: 2, title: 'Login works', preconditions: '', steps: [], priority: 'medium', status: 'draft', suite: '' }],
  issues: [], new_suites: [], existing_suites: [], can_import: true,
}

function api(projects: unknown[] = [project]) {
  const created: unknown[] = []
  const requests = mockApi(
    route('GET', '/api/v1/auth/me', () => json(me)),
    route('GET', `/api/v1/w/${WS}/projects`, () => page(projects)),
    route('POST', `/api/v1/w/${WS}/projects`, async (request) => {
      created.push(await request.json())
      return json({ id: NEW, name: 'login smoke', description: '', created_at: '', updated_at: '' }, 201)
    }),
    route('GET', `/api/v1/w/${WS}/reports/overview`, () => json([])),
    (request) => {
      const path = new URL(request.url).pathname
      if (request.method !== 'GET') return undefined
      if (path.endsWith('/test-cases')) return page([])
      if (path.endsWith('/suites') || path.endsWith('/test-runs')) return json([])
      for (const id of [PROJECT, NEW])
        if (path === `/api/v1/w/${WS}/projects/${id}`) return json({ ...project, id, name: id === NEW ? 'login smoke' : 'Checkout' })
      return undefined
    },
    route('POST', `/api/v1/w/${WS}/projects/${NEW}/imports/preview`, () => json(preview)),
  )
  return { requests, created }
}

function drop(target: HTMLElement, file: File) {
  const dataTransfer = { files: [file], types: ['Files'], dropEffect: 'none' }
  fireEvent.dragOver(target, { dataTransfer })
  const event = createEvent.drop(target, { dataTransfer })
  fireEvent(target, event)
}

describe('quick start', () => {
  it('turns a dropped spreadsheet into a new project and opens its import preview', async () => {
    const { requests, created } = api()
    const { router } = renderAt(`/w/${WS}/projects`)
    const zone = await screen.findByTestId('drop-zone')
    drop(zone, new File(['Title\nLogin works\n'], 'login_smoke.csv', { type: 'text/csv' }))

    expect(await screen.findByText('login_smoke.csv')).toBeDefined()
    expect(screen.getByText(/Test cases from a spreadsheet/)).toBeDefined()
    expect((screen.getByLabelText('New project name') as HTMLInputElement).value).toBe('login smoke')
    // nothing is uploaded before the user presses the button
    expect(requests.some((r) => r.method === 'POST')).toBe(false)

    await userEvent.setup().click(screen.getByRole('button', { name: 'Create project and preview the import' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}/projects/${NEW}/transfer`))
    expect(created).toEqual([{ name: 'login smoke', description: 'Started from login_smoke.csv' }])
    // the import page previews the handed-over file at once; saving still needs a confirm
    expect(await screen.findByRole('rowheader', { name: 'Login works' })).toBeDefined()
    expect(screen.getByText('login_smoke.csv', { selector: 'strong' })).toBeDefined()
    expect(requests.some((r) => new URL(r.url).pathname.endsWith('/imports'))).toBe(false)
    expect(screen.getByRole('button', { name: 'Import 1 test case' })).toBeDefined()
  })

  it('browses for a Playwright report and sends it to an existing project without creating one', async () => {
    const { created } = api()
    const { router } = renderAt(`/w/${WS}/projects`)
    const user = userEvent.setup()
    await screen.findByRole('link', { name: 'Checkout' })
    expect(screen.getByRole('button', { name: 'Browse files' })).toBeDefined()
    await user.upload(screen.getByLabelText('Choose a file to start from'), new File(['{"suites":[]}'], 'results.json', { type: 'application/json' }))

    await user.click(screen.getByRole('radio', { name: 'An existing project' }))
    expect((screen.getByLabelText('Project') as HTMLSelectElement).value).toBe(PROJECT)
    await user.click(screen.getByRole('button', { name: 'Continue to open the report import' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}/projects/${PROJECT}/test-runs`))
    expect(created).toEqual([])
    expect(await screen.findByText(/is ready from quick start/)).toBeDefined()
    expect((screen.getByRole('button', { name: 'Import report' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('explains a file it cannot use and offers no next step', async () => {
    const { requests } = api([])
    renderAt(`/w/${WS}/projects`)
    const zone = await screen.findByTestId('drop-zone')
    drop(zone, new File(['%PDF'], 'test-plan.pdf', { type: 'application/pdf' }))
    expect((await screen.findByText(/test-plan\.pdf: PDF and Word files/)).getAttribute('role')).toBe('alert')
    expect(screen.queryByRole('form', { name: 'Start from this file' })).toBeNull()
    expect(requests.some((r) => r.method === 'POST')).toBe(false)
  })

  it('starts a new project when the workspace has none, and catches files dropped outside the zone', async () => {
    api([])
    renderAt(`/w/${WS}/projects`)
    await screen.findByTestId('drop-zone')
    drop(document.body, new File(['Title\n'], 'cases.xlsx'))
    expect(await screen.findByText('cases.xlsx')).toBeDefined()
    expect((screen.getByRole('radio', { name: /An existing project/ }) as HTMLInputElement).disabled).toBe(true)
    expect((screen.getByRole('radio', { name: 'A new project' }) as HTMLInputElement).checked).toBe(true)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Choose another file' }))
    expect(screen.getByTestId('drop-zone')).toBeDefined()
  })
})
