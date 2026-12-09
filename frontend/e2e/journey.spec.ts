import { expect, test, type Page } from '@playwright/test'
import { REPORT } from './paths.ts'

const PASSWORD = 'correct horse battery staple'
const uniqueEmail = (who: string) => `${who}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`

async function register(page: Page, name: string) {
  await page.goto('/register')
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Email').fill(uniqueEmail(name.toLowerCase()))
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: /create account/i }).click()
  // Home is the chat; the project dashboard is Mission control.
  await expect(page.getByRole('heading', { name: 'What should we test?' })).toBeVisible()
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Mission control' }).click()
  await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible()
}

/** Fails the test on any uncaught error or CSP violation logged by the page. */
function watchForErrors(page: Page) {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error' && !/status of 40[134]/.test(m.text())) problems.push(m.text())
  })
  return problems
}

test('a QA lead signs up, builds a project with test cases, and signs out', async ({ page }) => {
  const problems = watchForErrors(page)

  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await register(page, 'Ada')

  await page.getByLabel('Project name').fill('Checkout')
  await page.getByLabel('Description').fill('Web store payments')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()

  await page.getByLabel('Suite name').fill('Smoke')
  await page.getByRole('button', { name: 'Add suite' }).click()
  await expect(page.locator('.chips li', { hasText: 'Smoke' })).toBeVisible()

  await page.getByRole('link', { name: 'New test case' }).click()
  await page.getByLabel('Title').fill('Pay with card')
  await page.getByLabel('Suite').selectOption({ label: 'Smoke' })
  await page.getByLabel('Status').selectOption('ready')
  await page.getByLabel('Step 1 action').fill('Add an item to the cart')
  await page.getByLabel('Step 1 expected result').fill('Cart shows 1 item')
  await page.getByRole('button', { name: 'Add step' }).click()
  await page.getByLabel('Step 2 action').fill('Pay with a test card')
  await page.getByRole('button', { name: 'Save' }).click()

  const row = page.locator('table.cases tbody tr', { hasText: 'Pay with card' })
  await expect(row).toContainText('Smoke')
  await expect(row).toContainText('ready')

  await page.getByLabel('Status').selectOption('draft')
  await expect(page.getByText('No test cases match.')).toBeVisible()
  await page.getByLabel('Status').selectOption('all')

  await page.getByRole('link', { name: 'Pay with card' }).click()
  await expect(page.getByLabel('Step 2 action')).toHaveValue('Pay with a test card')
  await page.getByLabel('Title').fill('Pay with a saved card')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('link', { name: 'Pay with a saved card' })).toBeVisible()

  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goBack()
  await expect(page).toHaveURL(/\/login$/)

  expect(problems).toEqual([])
})

test("one user cannot open another user's project", async ({ browser }) => {
  const alice = await browser.newPage()
  await register(alice, 'Alice')
  await alice.getByLabel('Project name').fill('Secret roadmap')
  await alice.getByRole('button', { name: 'Create project' }).click()
  await alice.getByRole('link', { name: 'Secret roadmap' }).click()
  const aliceUrl = alice.url()

  const bob = await browser.newPage() // separate context: separate cookies
  await register(bob, 'Bob')
  await bob.goto(aliceUrl)
  // Bob is not a member of Alice's workspace: he lands in his own, and sees nothing of hers.
  await expect(bob.getByRole('heading', { name: 'What should we test?' })).toBeVisible()
  await expect(bob).not.toHaveURL(aliceUrl)
  await expect(bob.getByText('Secret roadmap')).toHaveCount(0)

  const apiStatus = await bob.evaluate(async (url) => {
    const path = new URL(url).pathname
    return (await fetch(`/api/v1${path}`)).status
  }, aliceUrl)
  expect(apiStatus).toBe(404)
})

test('the app is installable and served with a strict CSP', async ({ page }) => {
  const response = await page.goto('/login')
  const csp = response?.headers()['content-security-policy'] ?? ''
  expect(csp).toContain("script-src 'self'")
  expect(csp).toContain("frame-ancestors 'none'")

  const manifestHref = await page.locator('link[rel="manifest"]').getAttribute('href')
  const manifest = await (await page.request.get(manifestHref ?? '')).json()
  expect(manifest.display).toBe('standalone')
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toEqual(
    expect.arrayContaining(['192x192', '512x512']),
  )
  await expect
    .poll(() => page.evaluate(async () => Boolean(await navigator.serviceWorker.getRegistration())))
    .toBe(true)

  const api = await page.request.get('/api/v1/health')
  expect(api.headers()['cache-control']).toBe('no-store')
  expect(api.headers()['x-content-type-options']).toBe('nosniff')
})

test('the assistant keeps context across turns and remembers between conversations', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Grace')
  await page.getByRole('link', { name: 'Assistant' }).click()
  await page.getByRole('button', { name: 'New conversation' }).click()
  await expect(page.getByRole('heading', { name: 'New conversation' })).toBeVisible()

  const say = async (text: string) => {
    await page.getByRole('textbox', { name: 'Message' }).fill(text)
    await page.getByRole('button', { name: 'Send' }).click()
  }
  await say('remember something')
  await expect(page.locator('.message.assistant').last()).toContainText('What should I remember?')
  await say('I prefer exploratory testing')
  await expect(page.locator('.message.assistant').last()).toContainText(
    "Got it. I'll remember your preference: exploratory testing.",
  )

  await page.getByRole('button', { name: 'New conversation' }).click()
  await expect(page.getByRole('heading', { name: 'New conversation' })).toBeVisible()
  await say('what is my preference?')
  await expect(page.locator('.message.assistant').last()).toContainText(
    'Your preference is exploratory testing.',
  )
  expect(problems).toEqual([])
})

test('the assistant answers QA questions from the knowledge base and cites it', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Linus')
  await page.getByRole('link', { name: 'Assistant' }).click()
  await page.getByRole('button', { name: 'New conversation' }).click()
  await expect(page.getByRole('heading', { name: 'New conversation' })).toBeVisible()
  await page.getByRole('textbox', { name: 'Message' }).fill('what is the difference between smoke and sanity testing?')
  await page.getByRole('button', { name: 'Send' }).click()
  const answer = page.locator('.message.assistant').last()
  await expect(answer).toContainText('Smoke testing vs sanity testing')
  await expect(answer).toContainText('Source: "Smoke testing vs sanity testing"')

  await page.getByRole('link', { name: 'Knowledge' }).click()
  await page.getByRole('searchbox').fill('flaky')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await page.getByRole('link', { name: 'Flaky tests' }).click()
  await expect(page.getByRole('heading', { name: 'Flaky tests', level: 1 })).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester generates boundary values and pairwise combinations', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Margaret')
  await page.getByRole('link', { name: 'Test design' }).click()
  await page.getByLabel('Minimum').fill('18')
  await page.getByLabel('Maximum').fill('65')
  await page.getByRole('button', { name: 'Generate boundaries' }).click()
  await expect(page.getByRole('list', { name: 'Boundary values' }).getByRole('listitem')).toHaveCount(6)
  await page.getByRole('button', { name: 'Generate combinations' }).click()
  await expect(page.getByText('6 rows cover every pair (all combinations: 12).')).toBeVisible()
  expect(problems).toEqual([])
})

test('the agent plans boundary test cases and saves them only after approval', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Katherine')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Checkout' })).toBeVisible()

  await page.getByRole('link', { name: 'Runs', exact: true }).click()
  await page.getByLabel('Field').fill('Age')
  await page.getByLabel('Minimum').fill('18')
  await page.getByLabel('Maximum').fill('65')
  await page.getByRole('button', { name: 'Plan run', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Approval needed' })).toBeVisible()
  await expect(page.locator('pre.preview')).toContainText('Age: 17 (just below the minimum)')
  await page.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(page.getByRole('status', { name: 'Run status' })).toHaveText('Done')
  await expect(page.getByText('Created 6 draft test cases')).toBeVisible()

  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()
  await expect(page.getByText('Age: 18 (the minimum) is accepted')).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester sees their work on the activity timeline, earns XP and logs time', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Grace')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Checkout' })).toBeVisible()

  await page.getByRole('link', { name: 'Activity', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Activity', level: 1 })).toBeVisible()
  await expect(page.getByText('20 XP', { exact: false }).first()).toBeVisible()
  const timeline = page.getByRole('list', { name: 'Timeline' })
  await expect(timeline).toContainText('Created project Checkout')
  await expect(page.getByRole('list', { name: 'Achievements' })).toContainText('Earned')

  await page.getByLabel(/Minutes/).fill('45')
  await page.getByLabel('Note').fill('Explored the coupon field')
  await page.getByRole('button', { name: 'Log time', exact: true }).click()
  const log = page.getByRole('list', { name: 'Your time log' })
  await expect(log).toContainText('45 min')
  await expect(page.getByText('45 min logged', { exact: false })).toBeVisible()
  await log.getByRole('button', { name: /Delete/ }).click()
  await expect(page.getByText('No time logged yet.')).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester imports test cases from a spreadsheet and downloads them as Excel', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Barbara')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()
  await page.getByRole('link', { name: 'Import or export' }).click()
  await expect(page.getByRole('heading', { name: 'Import and export', level: 1 })).toBeVisible()

  const csv = 'Test Case Title,Steps,Expected Result,Priority,Module\n' +
    'Pay by card,"1. Add item\n2. Pay",2. Receipt shown,High,Payments\n' +
    'Refund,Ask for refund,Refund issued,Low,Payments\n'
  await page.getByLabel('Spreadsheet file').setInputFiles({ name: 'cases.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await expect(page.getByText('2 test cases with 3 steps; new suites: Payments.')).toBeVisible()
  await expect(page.getByRole('rowheader', { name: 'Pay by card' })).toBeVisible()
  await page.getByRole('button', { name: 'Import 2 test cases' }).click()
  await expect(page.getByText('Imported 2 test cases and created 1 suite(s).')).toBeVisible()

  const downloading = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download' }).click()
  const download = await downloading
  expect(download.suggestedFilename()).toMatch(/^Checkout-test-cases-\d{8}\.xlsx$/)

  await page.getByRole('link', { name: 'View them' }).click()
  await expect(page.getByRole('link', { name: 'Pay by card' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Refund' })).toBeVisible()

  // Quick start: drop the same spreadsheet on the Projects page, into a new project named after it
  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  const zone = page.getByTestId('drop-zone')
  const dropped = await page.evaluateHandle((text) => {
    const data = new DataTransfer()
    data.items.add(new File([text], 'login_smoke.csv', { type: 'text/csv' }))
    return data
  }, csv)
  await zone.dispatchEvent('dragover', { dataTransfer: dropped })
  await zone.dispatchEvent('drop', { dataTransfer: dropped })
  await expect(page.getByLabel('New project name')).toHaveValue('login smoke')
  await page.getByRole('button', { name: 'Create project and preview the import' }).click()
  await expect(page.getByText(/from quick start/)).toBeVisible()
  await expect(page.getByText('2 test cases with 3 steps; new suites: Payments.')).toBeVisible()
  await page.getByRole('button', { name: 'Import 2 test cases' }).click()
  await expect(page.getByText('Imported 2 test cases and created 1 suite(s).')).toBeVisible()
  await page.getByRole('link', { name: 'View them' }).click()
  await expect(page.getByRole('heading', { name: 'login smoke' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Pay by card' })).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester runs the ready cases, fails one with a note, and completes the run', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Grace')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()
  for (const title of ['Pay by card', 'Refund']) {
    await page.getByRole('link', { name: 'New test case' }).click()
    await page.getByLabel('Title').fill(title)
    await page.getByLabel('Status').selectOption('ready')
    await page.getByRole('button', { name: /save/i }).click()
    await expect(page.getByRole('link', { name: title })).toBeVisible()
  }

  await page.getByRole('link', { name: 'Test runs' }).click()
  await page.getByLabel('Run name').fill('Release 1')
  await page.getByLabel('Environment').fill('staging')
  await page.getByRole('button', { name: 'Start run' }).click()
  await expect(page.getByRole('heading', { name: 'Release 1', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Pay by card', level: 2 })).toBeVisible()

  await page.getByLabel('Note').fill('Card declined on staging')
  await page.getByRole('group', { name: 'Record result' }).getByRole('button', { name: 'Fail' }).click()
  await expect(page.getByRole('heading', { name: 'Refund', level: 2 })).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText(/2 of 2 run · 1 passed · 1 failed/)).toBeVisible()
  await page.getByRole('button', { name: 'Complete run' }).click()
  await expect(page.getByRole('button', { name: 'Reopen run' })).toBeVisible()

  await page.getByRole('link', { name: '← Test runs' }).click()
  await expect(page.getByText(/Completed · staging · 2 of 2 run .* pass rate 50%/)).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester reports a defect from a failed result, attaches evidence, and verifies the fix', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Margaret')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()
  await page.getByRole('link', { name: 'New test case' }).click()
  await page.getByLabel('Title').fill('Apply coupon')
  await page.getByLabel('Status').selectOption('ready')
  await page.getByLabel('Step 1 action').fill('Apply SAVE10')
  await page.getByLabel('Step 1 expected result').fill('Total drops by 10%')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('link', { name: 'Apply coupon' })).toBeVisible()

  await page.getByRole('link', { name: 'Test runs' }).click()
  await page.getByLabel('Run name').fill('Sprint 7')
  await page.getByRole('button', { name: 'Start run' }).click()
  await page.getByLabel('Step 1 outcome').selectOption('failed')
  await page.getByLabel('Note').fill('Total shows 0.00')
  await page.getByRole('group', { name: 'Record result' }).getByRole('button', { name: 'Fail' }).click()
  await page.getByRole('link', { name: 'Report defect' }).click()

  await expect(page.getByLabel('Actual result')).toHaveValue('Total shows 0.00')
  await expect(page.getByLabel('Steps to reproduce')).toHaveValue('1. Apply SAVE10')
  await page.getByLabel('Title').fill('Apply coupon: app crashes and total is 0')
  await page.getByRole('button', { name: 'Suggest severity and find duplicates' }).click()
  await page.getByRole('button', { name: 'Use critical' }).click()
  await page.getByRole('button', { name: 'Report defect' }).click()
  await expect(page.getByRole('heading', { name: 'DEF-1 Apply coupon: app crashes and total is 0' })).toBeVisible()

  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')
  await page.getByLabel('Add evidence').setInputFiles({ name: 'total.png', mimeType: 'image/png', buffer: png })
  await expect(page.getByRole('img', { name: 'Screenshot total.png' })).toBeVisible()

  const move = page.getByRole('group', { name: 'Move defect' })
  await move.getByRole('button', { name: 'Accept' }).click()
  await page.getByLabel('Build').fill('1.4.2')
  await move.getByRole('button', { name: 'Mark fixed' }).click()
  await expect(page.getByText(/fixed in 1.4.2/)).toBeVisible()
  await page.getByLabel('Build').fill('1.4.2')
  await move.getByRole('button', { name: 'Verify fix' }).click()
  await expect(page.getByRole('status', { name: 'Defect status' })).toHaveText('Verified')

  await page.getByRole('link', { name: '← Defects' }).click()
  await page.getByLabel('Show').selectOption('done')
  await expect(page.getByRole('link', { name: 'Apply coupon: app crashes and total is 0' })).toBeVisible()
  expect(problems).toEqual([])
})

test('a tester imports a Playwright report and approves one draft defect and rejects the other', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Katherine')
  await page.getByLabel('Project name').fill('Checkout')
  await page.getByRole('button', { name: 'Create project', exact: true }).click()
  await page.getByRole('link', { name: 'Checkout' }).click()
  await page.getByRole('link', { name: 'Test runs' }).click()

  await page.getByLabel('Report file').setInputFiles(REPORT)
  await page.getByLabel('Name for the imported run').fill('Nightly')
  await page.getByRole('button', { name: 'Import report' }).click()
  const result = page.getByRole('status', { name: 'Import result' })
  await expect(result).toContainText('14 tests, 8 passed, 4 failed, 2 skipped, 2 flaky')
  await expect(result).toContainText('2 distinct failure(s); 2 new draft defect(s)')

  await result.getByRole('link', { name: 'Review draft defects' }).click()
  await expect(page.getByRole('heading', { name: 'Review draft defects' })).toBeVisible()
  await page.getByLabel('Decision for DEF-2').selectOption('reject')
  await page.getByRole('button', { name: 'Submit decisions for 2 draft(s)' }).click()
  await expect(page.getByRole('status', { name: 'Review result' })).toHaveText('Approved 1, merged 0, rejected 1.')
  await expect(page.getByText('No drafts waiting for review.')).toBeVisible()

  await page.getByRole('link', { name: '← Defects' }).click()
  await expect(page.locator('table tbody tr')).toHaveCount(1)
  await expect(page.locator('table tbody tr')).toContainText('DEF-1')

  // The report reflects the import: one run, the approved defect, and the flaky test.
  await page.goto(page.url().replace(/\/defects$/, '/report'))
  await expect(page.getByRole('heading', { level: 1, name: 'Report: Checkout' })).toBeVisible()
  const trend = page.getByRole('region', { name: 'Pass rate in the latest completed runs' })
  await expect(trend.getByRole('row', { name: /Nightly/ })).toContainText('67%')
  await expect(page.getByRole('region', { name: 'Findings' })).toContainText(
    "'Checkout > shows a receipt (flaky)' on desktop looks flaky (score 100 of 100).",
  )
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'PDF' }).click()
  expect((await download).suggestedFilename()).toMatch(/^Checkout-report-\d{4}-\d{2}-\d{2}\.pdf$/)

  // The flaky test radar scores the retried test in both browsers, with evidence and a next step.
  await page.getByRole('link', { name: 'Open the flaky test radar' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Flaky test radar' })).toBeVisible()
  const desktop = page.getByRole('meter', { name: 'Checkout > shows a receipt (flaky) (desktop) flakiness score' })
  await expect(desktop).toHaveAttribute('aria-valuenow', '100')
  await expect(page.getByText('Passed only on a retry in 1 of 1 run.').first()).toBeVisible()
  await expect(page.getByText('Investigate:').first()).toBeVisible()
  expect(problems).toEqual([])
})

test('a fresher practises in the Learning Lab, learns from feedback, and passes a mission for XP', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Lin')
  await page.getByRole('link', { name: 'Learning Lab' }).first().click()
  await expect(page.getByRole('heading', { name: 'Your skills: 0 of 6 missions passed' })).toBeVisible()
  await page.getByRole('link', { name: 'Read a Playwright failure' }).click()

  await page.getByLabel('Flaky test').check()
  await page.getByLabel('The network is slow').check()
  await page.getByLabel('Rerun until it passes').check()
  await page.getByRole('button', { name: 'Check my answer' }).click()
  const result = page.getByRole('status', { name: 'Result' })
  await expect(result.getByRole('heading')).toHaveText(/^Not yet: /)
  await expect(result).not.toContainText('XP')

  await page.getByLabel('Timeout', { exact: true }).check()
  await page.getByLabel('The button’s selector changed').check()
  await page.getByLabel('Update the locator in the test').check()
  await page.getByRole('button', { name: 'Check my answer' }).click()
  await expect(result.getByRole('heading')).toHaveText('Passed: 100%')
  await expect(result).toContainText('+25 XP')

  await page.getByRole('link', { name: '← Learning Lab' }).click()
  await expect(page.getByRole('heading', { name: 'Your skills: 1 of 6 missions passed' })).toBeVisible()
  expect(problems).toEqual([])
})

test('an owner connects their own model and the assistant uses it only when FORGE cannot answer', async ({ page }) => {
  const problems = watchForErrors(page)
  await register(page, 'Alan')
  await page.getByRole('link', { name: 'Models', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Models', level: 1 })).toBeVisible()
  await page.getByLabel('Provider').selectOption('custom')
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Lab model')
  await page.getByLabel('Server address').fill('http://127.0.0.1:4599/v1')
  // the server lists the fake model live, so the model field becomes a dropdown
  await page.getByRole('combobox', { name: 'Model', exact: true }).selectOption('fake-qa-model')
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  const connections = page.getByRole('list', { name: 'Connections' })
  await expect(connections).toContainText('Lab model')
  await expect(connections).toContainText('used for the assistant')

  await page.getByRole('button', { name: 'Check connection' }).click()
  await expect(connections).toContainText('Connected')
  await expect(connections).toContainText('1 model available')
  await page.getByRole('button', { name: 'Try it' }).click()
  await expect(page.getByRole('status', { name: 'Answer from Lab model' })).toContainText('Fake model reply to:')

  await page.getByRole('link', { name: 'Assistant', exact: true }).click()
  await page.getByRole('button', { name: 'New conversation' }).click()
  const say = async (text: string) => {
    await page.getByRole('textbox', { name: 'Message' }).fill(text)
    await page.getByRole('button', { name: 'Send' }).click()
  }
  await say('hello')
  await expect(page.locator('.message.assistant').last()).toContainText('Hello Alan')
  await say('what is the capital of peru')
  await expect(page.getByText('Fake model reply to: what is the capital of peru')).toBeVisible()
  await expect(page.getByText('Answered by Lab model (fake-qa-model)', { exact: false })).toBeVisible()
  expect(problems).toEqual([])
})
