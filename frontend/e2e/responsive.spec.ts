import { readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { DATA } from './paths.ts'

/**
 * Every page at every supported screen size (projects in playwright.config.ts):
 * nothing overflows sideways, navigation is reachable, touch targets are big enough on
 * touch screens, and a screenshot is attached to the report for review.
 */
const data = () =>
  JSON.parse(readFileSync(DATA, 'utf8')) as {
    ws: string
    projectId: string
    caseId: string
    conversationId: string
    runId: string
    testRunId: string
    defectId: string
    importedRunId: string
  }

const PHONE_MAX = 639 // matches the phone breakpoint in src/index.css
const TAP = 44

async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement
    const wide = [...document.querySelectorAll<HTMLElement>('body *')]
      .filter((el) => el.getBoundingClientRect().right > doc.clientWidth + 1)
      .filter((el) => getComputedStyle(el).position !== 'fixed' && el.closest('.conversation-list') === null)
      .filter((el) => el.closest('dialog:not([open]), .visually-hidden') === null) // not painted
      .slice(0, 5)
      .map((el) => `${el.tagName.toLowerCase()}.${el.className}`)
    return { scroll: doc.scrollWidth, client: doc.clientWidth, wide }
  })
  expect(overflow.wide, `elements wider than the screen`).toEqual([])
  expect(overflow.scroll).toBeLessThanOrEqual(overflow.client + 1)
}

async function expectTouchTargets(page: Page) {
  const small = await page.evaluate((min) => {
    return [...document.querySelectorAll<HTMLElement>('button, input, select, textarea, a.button, a.google-button')]
      .filter((el) => el.offsetParent !== null)
      .filter((el) => el.getBoundingClientRect().height < min - 0.5)
      .map((el) => `${el.tagName.toLowerCase()} "${el.textContent?.trim() || el.getAttribute('aria-label')}"`)
  }, TAP)
  expect(small, 'controls smaller than 44px on a touch screen').toEqual([])
}

async function expectNavigation(page: Page) {
  const width = page.viewportSize()?.width ?? 1280
  const projectsLink = page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Projects' })
  if (width <= PHONE_MAX) {
    await expect(projectsLink).toBeHidden()
    await page.getByRole('button', { name: 'Menu' }).click()
    await expect(projectsLink).toBeVisible()
    await page.getByRole('button', { name: 'Close' }).click()
    await expect(projectsLink).toBeHidden()
  } else {
    await expect(projectsLink).toBeVisible()
    await expect(page.getByRole('button', { name: 'Menu' })).toBeHidden()
  }
}

type Data = ReturnType<typeof data>
const heading = (name: string) => (page: Page) => page.getByRole('heading', { name, exact: true })
const PAGES = [
  { name: 'today', path: (d: Data) => `/w/${d.ws}`, ready: heading('Needs you') },
  { name: 'mission control', path: (d: Data) => `/w/${d.ws}/dashboard`, ready: heading('Projects') },
  { name: 'projects', path: (d: Data) => `/w/${d.ws}/projects`, ready: heading('Projects') },
  { name: 'project', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}`, ready: heading('Test cases') },
  {
    name: 'test case editor',
    path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/cases/${d.caseId}`,
    ready: heading('Edit test case'),
  },
  {
    name: 'new test case',
    path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/cases/new`,
    ready: heading('New test case'),
  },
  {
    name: 'assistant',
    path: (d: Data) => `/w/${d.ws}/assistant/${d.conversationId}`,
    ready: (page: Page) => page.getByText('Got it.').first(),
  },
  { name: 'knowledge', path: (d: Data) => `/w/${d.ws}/knowledge`, ready: heading('Knowledge') },
  {
    name: 'knowledge search',
    path: (d: Data) => `/w/${d.ws}/knowledge?q=boundary%20values`,
    ready: (page: Page) => page.getByRole('link', { name: 'Boundary value analysis' }),
  },
  {
    name: 'knowledge article',
    path: (d: Data) => `/w/${d.ws}/knowledge/decision-table-testing`,
    ready: heading('Decision table testing'),
  },
  { name: 'test design', path: (d: Data) => `/w/${d.ws}/design`, ready: heading('Test design') },
  { name: 'runs', path: (d: Data) => `/w/${d.ws}/runs`, ready: heading('Runs') },
  { name: 'run approval', path: (d: Data) => `/w/${d.ws}/runs/${d.runId}`, ready: heading('Approval needed') },
  { name: 'activity', path: (d: Data) => `/w/${d.ws}/activity`, ready: heading('Activity') },
  { name: 'import and export', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/transfer`, ready: heading('Import and export') },
  { name: 'test runs', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/test-runs`, ready: heading('Test runs') },
  {
    name: 'test run',
    path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/test-runs/${d.testRunId}`,
    ready: heading('Release 1.4 regression'),
  },
  { name: 'defects', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/defects`, ready: heading('Defects') },
  { name: 'new defect', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/defects/new`, ready: heading('Report defect') },
  {
    name: 'defect',
    path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/defects/${d.defectId}`,
    ready: (page: Page) => page.getByText('TypeError: Cannot read properties'),
  },
  { name: 'draft review', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/defects/drafts`, ready: heading('Review draft defects') },
  {
    name: 'imported run',
    path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/test-runs/${d.importedRunId}`,
    ready: heading('Nightly regression'),
  },
  { name: 'report', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/report`, ready: heading('Report: Checkout with a deliberately long project name to test wrapping') },
  { name: 'flaky radar', path: (d: Data) => `/w/${d.ws}/projects/${d.projectId}/flaky`, ready: heading('Flaky test radar') },
  { name: 'learning lab', path: (d: Data) => `/w/${d.ws}/learn`, ready: heading('Learning Lab') },
  { name: 'mission', path: (d: Data) => `/w/${d.ws}/learn/decision-table-shipping`, ready: heading('Build a decision table for shipping') },
  { name: 'your PC', path: (d: Data) => `/w/${d.ws}/computer`, ready: heading('Your PC') },
]

for (const p of PAGES) {
  test(`${p.name} fits the screen`, async ({ page }, info) => {
    await page.goto(p.path(data()))
    await expect(p.ready(page)).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await expectNavigation(page)
    if (info.project.use.hasTouch) await expectTouchTargets(page)
    await info.attach(`${p.name}-${info.project.name}`, {
      body: await page.screenshot({ fullPage: true }),
      contentType: 'image/png',
    })
  })
}

test('login fits the screen', async ({ browser }, info) => {
  const context = await browser.newContext({ ...info.project.use, storageState: undefined })
  const page = await context.newPage()
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Log in to FORGE' })).toBeVisible()
  // The e2e backend has a (dummy) Google client, so the Google button is part of the check.
  await expect(page.getByRole('link', { name: 'Continue with Google' })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  if (info.project.use.hasTouch) await expectTouchTargets(page)
  await context.close()
})

test('account fits the screen', async ({ page }, info) => {
  await page.goto('/account')
  await expect(page.getByRole('heading', { name: 'Your account' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Connect Google' })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  if (info.project.use.hasTouch) await expectTouchTargets(page)
})

test('HUD quick actions fit the screen', async ({ page }, info) => {
  await page.goto(`/w/${data().ws}/dashboard`)
  await page.getByRole('button', { name: 'Open quick actions' }).click()
  const items = page.getByRole('menuitem')
  await expect(items).toHaveCount(5)
  const outside = await items.evaluateAll((els) =>
    els
      .map((el) => el.getBoundingClientRect())
      .filter((r) => r.left < 0 || r.top < 0 || r.right > window.innerWidth || r.bottom > window.innerHeight).length,
  )
  expect(outside, 'radial items outside the viewport').toBe(0)
  if (info.project.use.hasTouch) await expectTouchTargets(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toBeHidden()
})
