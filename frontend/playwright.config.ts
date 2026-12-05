import { defineConfig, devices } from '@playwright/test'

/**
 * End-to-end journey against the real stack: the built PWA (vite preview, with the production
 * CSP) in front of uvicorn and Postgres. The database URLs come from the environment, as in CI.
 *
 *   pnpm e2e            # starts both servers unless they are already running
 */
const CI = Boolean(process.env.CI)
const executablePath = process.env.PW_CHROMIUM_PATH // optional: a preinstalled Chromium

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: CI,
  retries: 0,
  reporter: CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://localhost:4173',
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], launchOptions: executablePath ? { executablePath } : {} },
    },
  ],
  webServer: [
    {
      command: 'uv run uvicorn forge_app.main:create_app --factory --port 8000',
      cwd: '../backend',
      url: 'http://localhost:8000/api/v1/health',
      reuseExistingServer: !CI,
      timeout: 60_000,
    },
    {
      command: 'pnpm build && pnpm preview --port 4173 --strictPort',
      url: 'http://localhost:4173',
      reuseExistingServer: !CI,
      timeout: 120_000,
    },
  ],
})
