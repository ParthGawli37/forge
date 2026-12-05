import { expect, test } from '@playwright/test'

const PAGE = '<h1>Checkout</h1><p id="total">Total: 0.00</p><button id="apply">Apply coupon</button>'

test.describe('Checkout', () => {
  test('shows the checkout heading', { tag: '@smoke' }, async ({ page }) => {
    await page.setContent(PAGE)
    await expect(page.getByRole('heading', { name: 'Checkout' })).toBeVisible()
  })

  test('applies a coupon to the total', { tag: '@smoke' }, async ({ page }) => {
    await page.setContent(PAGE)
    await page.click('#apply')
    await expect(page.locator('#total')).toHaveText('Total: 90.00', { timeout: 500 })
  })

  test('pays with a saved card', async ({ page }) => {
    await page.setContent(PAGE)
    await page.click('#pay-btn', { timeout: 500 })
  })

  test('shows a receipt (flaky)', async ({ page }, info) => {
    await page.setContent(PAGE)
    expect(info.retry, 'fails on the first attempt only').toBeGreaterThan(0)
  })

  test.skip('refunds an order', async () => {})

  test('known bug: currency symbol', async ({ page }) => {
    test.fail()
    await page.setContent(PAGE)
    await expect(page.locator('#total')).toContainText('$', { timeout: 300 })
  })
})
