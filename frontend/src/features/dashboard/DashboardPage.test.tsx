import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, PROJECT, renderAt, route, WS } from '../../test/utils'

const project = { id: PROJECT, name: 'Checkout', description: 'Payments', created_at: '', updated_at: '' }
const tc = (id: string, status: string, priority = 'medium', suite: string | null = 's1', steps = [{ action: 'Do', expected: 'Done' }]) => ({
  id, project_id: PROJECT, suite_id: suite, title: `Case ${id}`, preconditions: '', priority, status,
  steps, created_at: '', updated_at: '',
})

function api() {
  return mockApi(
    route('GET', '/api/v1/auth/me', () => json(me)),
    route('GET', `/api/v1/w/${WS}/projects`, () => json({ items: [project], total: 1, limit: 50, offset: 0 })),
    route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/test-cases`, () =>
      json({ items: [tc('a', 'ready', 'high'), tc('b', 'ready'), tc('c', 'draft', 'low', null, [])], total: 3, limit: 50, offset: 0 }),
    ),
    route('GET', `/api/v1/w/${WS}/projects/${PROJECT}/suites`, () => json([{ id: 's1', project_id: PROJECT, name: 'Smoke', description: '' }])),
    route('GET', `/api/v1/w/${WS}/progress`, () => json(progress)),
    route('GET', `/api/v1/w/${WS}/reports/overview`, () =>
      json([{ project_id: PROJECT, name: 'Checkout', active_cases: 3, ready_cases: 2, active_defects: 2, critical_defects: 1, last_pass_rate: 0.75, last_run_at: '2026-12-05T10:00:00Z', flaky_tests: 0 }]),
    ),
  )
}

// server-computed progress (GET /progress): the dashboard shows it as is, never its own estimate
const progress = {
  xp: 85, level: 2, rank: 'Bug Spotter', level_xp: 50, next_level_xp: 200, streak: 4, earned: ['launch', 'first-case'],
  achievements: [
    { id: 'launch', title: 'Mission launched', detail: 'Create your first project.', earned: true, current: 1, target: 1 },
    { id: 'first-case', title: 'First test written', detail: 'Write your first test case.', earned: true, current: 1, target: 1 },
    { id: 'ready-5', title: 'Ready for launch', detail: 'Get 5 test cases ready to run.', earned: false, current: 2, target: 5 },
  ],
  stats: {},
}

describe('mission control', () => {
  it('lands on the dashboard with totals, readiness, missions and the projects panel', async () => {
    api()
    renderAt(`/w/${WS}/dashboard`)
    expect(await screen.findByText('Mission control', { selector: '.eyebrow' })).toBeDefined()
    expect(screen.getByRole('heading', { name: 'Projects' })).toBeDefined()
    await waitFor(() => expect(screen.getByRole('img', { name: '67% of active test cases are ready' })).toBeDefined())
    // the accessible (final) numbers, independent of the count-up animation
    const tiles = screen.getByText('Ready to run').closest('.kpi') as HTMLElement
    expect(within(tiles).getByText('2', { selector: '.visually-hidden' })).toBeDefined()
    expect(screen.getByRole('progressbar', { name: 'All high-risk cases ready' }).getAttribute('aria-valuenow')).toBe('100')
    expect(screen.getByRole('link', { name: 'Checkout' })).toBeDefined()
    // charts are generated from the data, most urgent first, each with a text alternative
    expect(screen.getByRole('heading', { name: 'Test design quality' })).toBeDefined()
    expect(screen.getByText('1 case has no steps.', { selector: '.visually-hidden' })).toBeDefined()
    const table = screen.getByRole('table', { name: 'Test design quality' })
    expect(within(table).getByText('Checkout')).toBeDefined()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Risk matrix' }))
    expect(screen.getByText('Every high and critical case is ready to run.', { selector: '.visually-hidden' })).toBeDefined()
  })

  it('opens the command palette with Ctrl+K and jumps to a new test case', async () => {
    api()
    const { router } = renderAt(`/w/${WS}/dashboard`)
    const user = userEvent.setup()
    await screen.findByRole('link', { name: 'Checkout' })
    await user.keyboard('{Control>}k{/Control}')
    const input = await screen.findByRole('combobox', { name: 'Search commands' })
    await user.type(input, 'new check')
    expect(screen.getByRole('option', { name: /New test case in Checkout/ }).getAttribute('aria-selected')).toBe('true')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}/projects/${PROJECT}/cases/new`))
  })

  it('opens bug capture with paste or pick when screen capture is unavailable', async () => {
    api()
    renderAt(`/w/${WS}/dashboard`)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Capture a screenshot for a bug report' }))
    expect(await screen.findByRole('heading', { name: 'Bug capture' })).toBeDefined()
    expect(screen.getByText('Paste a screenshot (Ctrl+V), or pick an image.')).toBeDefined()
    expect((screen.getByRole('button', { name: 'Copy bug report' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('offers HUD quick actions in a radial menu that Escape closes', async () => {
    localStorage.removeItem('forge:hud')
    api()
    const { router } = renderAt(`/w/${WS}/dashboard`)
    const user = userEvent.setup()
    await screen.findByRole('link', { name: 'Checkout' })
    await user.click(screen.getByRole('button', { name: 'Open quick actions' }))
    const menu = screen.getByRole('menu', { name: 'Quick actions' })
    expect(within(menu).getAllByRole('menuitem').map((b) => b.getAttribute('aria-label'))).toEqual([
      'New case in Checkout', 'Capture a bug', 'Ask the assistant', 'All projects', 'Search everything',
    ])
    expect(document.activeElement?.getAttribute('aria-label')).toBe('New case in Checkout')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Open quick actions' }))
    await user.click(screen.getByRole('menuitem', { name: 'All projects' }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${WS}/projects`))
  })

  it('remembers when HUD mode is turned off', async () => {
    localStorage.removeItem('forge:hud')
    api()
    renderAt(`/w/${WS}/dashboard`)
    const user = userEvent.setup()
    const toggle = await screen.findByRole('button', { name: /HUD mode on/ })
    expect(toggle.getAttribute('aria-pressed')).toBe('true')
    await user.click(toggle)
    expect(screen.getByRole('button', { name: /HUD mode off/ }).getAttribute('aria-pressed')).toBe('false')
    expect(localStorage.getItem('forge:hud')).toBe('off')
    expect(screen.queryByRole('button', { name: 'Open quick actions' })).toBeNull()
    localStorage.removeItem('forge:hud')
  })

  it('shows XP, level, streak and badge progress from the server and celebrates new badges once', async () => {
    localStorage.removeItem(`forge:achievements:${me.id}`)
    api()
    renderAt(`/w/${WS}/dashboard`)
    expect(await screen.findByText('Level 2 · 85 XP')).toBeDefined()
    expect(screen.getByText('4-day streak', { exact: false })).toBeDefined()
    expect(screen.getByText('115 XP to level 3', { exact: false })).toBeDefined()
    expect(screen.getByRole('progressbar', { name: 'Progress to next level' }).getAttribute('aria-valuenow')).toBe('23')
    expect(screen.getByText('2 of 3')).toBeDefined()
    expect(screen.getByText('2 of 5')).toBeDefined()
    await waitFor(() => expect(JSON.parse(localStorage.getItem(`forge:achievements:${me.id}`) ?? '[]')).toEqual(['launch', 'first-case']))
  })

  it('keeps a projects-only page for the Projects link', async () => {
    api()
    renderAt(`/w/${WS}/projects`)
    expect(await screen.findByRole('heading', { level: 1, name: 'Projects' })).toBeDefined()
    expect(await screen.findByText('2 active defect(s), 1 critical · last run 75% passed')).toBeDefined()
  })
})
