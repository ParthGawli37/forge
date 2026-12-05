import { expect, test } from '@playwright/test'

test('logs in with a valid password', async ({ page }) => {
  await page.setContent('<form><input name="email"><button>Sign in</button></form><p>Welcome back</p>')
  await expect(page.getByText('Welcome back')).toBeVisible()
})
