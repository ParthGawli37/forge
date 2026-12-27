import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { test as setup } from '@playwright/test'
import { DATA, REPORT, STORAGE } from './paths.ts'

const H = { 'x-forge-csrf': '1' }

/** Registers one user, creates sample data through the API and saves the session cookie. */
setup('seed an account with sample data', async ({ page, baseURL }) => {
  const api = (path: string) => `${baseURL}/api/v1${path}`
  const email = `viewports-${Date.now()}@example.com`
  await page.request.post(api('/auth/register'), {
    headers: H,
    data: { email, password: 'correct horse battery staple', display_name: 'Viewport Tester' },
  })
  const me = await (await page.request.get(api('/auth/me'))).json()
  const ws = me.workspaces[0].id
  const post = async (path: string, data?: unknown) =>
    (await page.request.post(api(`/w/${ws}${path}`), { headers: H, data })).json()

  const project = await post('/projects', {
    name: 'Checkout with a deliberately long project name to test wrapping',
    description: 'Web store payments, refunds and coupons across every supported browser',
  })
  await post('/projects', { name: 'Mobile App', description: 'Android and iOS' })
  const suite = await post(`/projects/${project.id}/suites`, { name: 'Smoke' })
  let caseId = ''
  for (const [title, status] of [
    ['Pay with a saved card and confirm the order email arrives within one minute', 'ready'],
    ['Refund a cancelled order', 'draft'],
  ]) {
    const created = await post(`/projects/${project.id}/test-cases`, {
      title,
      status,
      suite_id: suite.id,
      steps: [
        { action: 'Add an item to the cart', expected: 'Cart shows 1 item' },
        { action: 'Pay with the saved card', expected: 'Confirmation is shown' },
      ],
    })
    caseId ||= created.id
  }
  await post('/monitor/sources', { repo: 'a-company-with-a-long-name/its-very-long-repository-name-for-wrapping' })
  await post('/monitor/checklist', {
    title: 'Retest the saved-card payment on staging and reply to the release thread before the evening call',
    due_at: '2026-01-01T09:00:00Z',
  })
  const conversation = await post('/conversations')
  for (const text of ['hi', 'list my projects', 'remember something', 'I prefer BDD']) {
    await post(`/conversations/${conversation.id}/messages`, { text })
  }

  const run = await post('/runs', {
    task: 'boundary_test_cases',
    params: { project: project.name, field: 'Quantity', min: 1, max: 10 },
  })

  const testRun = await post(`/projects/${project.id}/test-runs`, { name: 'Release 1.4 regression', environment: 'staging' })

  const defect = await post(`/projects/${project.id}/defects`, {
    title: 'Coupon SAVE10 sets the checkout total to zero on every supported browser',
    severity: 'major',
    steps_to_reproduce: '1. Add an item\n2. Apply SAVE10',
    expected_result: 'Total drops by 10%',
    actual_result: 'Total shows 0.00',
  })
  const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
  for (const [name, mimeType, buffer] of [
    ['checkout.png', 'image/png', Buffer.from(PNG, 'base64')],
    ['console.log', 'text/plain', Buffer.from('TypeError: Cannot read properties of undefined (reading total)\n    at applyCoupon (cart.js:42)\n')],
  ] as const) {
    await page.request.post(api(`/w/${ws}/defects/${defect.id}/attachments`), {
      headers: H,
      multipart: { file: { name, mimeType, buffer } },
    })
  }

  const imported = await (
    await page.request.post(api(`/w/${ws}/projects/${project.id}/imports/playwright`), {
      headers: H,
      multipart: {
        file: { name: 'results.json', mimeType: 'application/json', buffer: readFileSync(REPORT) },
        run_name: 'Nightly regression',
      },
    })
  ).json()

  mkdirSync('e2e/.auth', { recursive: true })
  writeFileSync(
    DATA,
    JSON.stringify({ ws, projectId: project.id, caseId, conversationId: conversation.id, runId: run.id, testRunId: testRun.id, defectId: defect.id, importedRunId: imported.test_run_id }),
  )
  await page.context().storageState({ path: STORAGE })
})
