import { defineConfig, devices } from '@playwright/test'
import { STORAGE } from './e2e/paths.ts'

/**
 * End-to-end journey against the real stack: the built PWA (vite preview, with the production
 * CSP) in front of uvicorn and Postgres. The database URLs come from the environment, as in CI.
 *
 *   pnpm e2e            # starts both servers unless they are already running
 */
const CI = Boolean(process.env.CI)
const executablePath = process.env.PW_CHROMIUM_PATH // optional: a preinstalled Chromium
const launchOptions = executablePath ? { executablePath } : {}

/** Screen sizes checked in CI. Breakpoints in src/index.css: 640, 1024, 1600. */
export const VIEWPORTS = [
  { name: 'phone', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
  { name: 'phone-small', viewport: { width: 320, height: 640 }, isMobile: true, hasTouch: true },
  { name: 'tablet', viewport: { width: 820, height: 1180 }, isMobile: true, hasTouch: true },
  { name: 'laptop', viewport: { width: 1366, height: 768 } },
  { name: 'large', viewport: { width: 1920, height: 1080 } },
]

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
    // User journeys, on a desktop browser.
    { name: 'journey', testMatch: 'journey.spec.ts', use: { ...devices['Desktop Chrome'], launchOptions } },
    // One account with sample data, shared by the viewport checks (keeps sign-ups under the limit).
    { name: 'seed', testMatch: 'seed.setup.ts', use: { launchOptions } },
    // Every page at every screen size the product supports (Parth, 5 Dec 2026).
    ...VIEWPORTS.map(({ name, ...viewport }) => ({
      name,
      testMatch: 'responsive.spec.ts',
      dependencies: ['seed'],
      use: { ...viewport, storageState: STORAGE, launchOptions },
    })),
  ],
  webServer: [
    {
      // OpenAI-compatible stand-in for a bring-your-own-key model (M14 journey).
      command: 'node e2e/fake-model-server.mjs',
      url: 'http://127.0.0.1:4599/health',
      reuseExistingServer: !CI,
      timeout: 10_000,
    },
    {
      command: 'uv run uvicorn forge_app.main:create_app --factory --port 8000',
      cwd: '../backend',
      // Each journey signs up a fresh user; the production default is 10 per IP per hour.
      // A dummy Google client so the login page shows the Google button (never clicked: the real
      // Google flow is tested in the backend against a fake Google).
      env: {
        REGISTER_LIMIT_PER_HOUR: '100',
        GOOGLE_CLIENT_ID: 'e2e-dummy.apps.googleusercontent.com',
        GOOGLE_CLIENT_SECRET: 'e2e-dummy-secret',
        PUBLIC_BASE_URL: 'http://localhost:4173',
        // The journey still covers the Models page, which installs switch on with this.
        MODEL_PROVIDERS_ENABLED: 'true',
      },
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
