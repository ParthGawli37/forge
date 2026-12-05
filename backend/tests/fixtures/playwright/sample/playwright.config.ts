import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests',
  retries: 1,
  timeout: 3000,
  projects: [
    { name: 'desktop', use: { viewport: { width: 1280, height: 800 }, launchOptions: { executablePath: '/opt/pw-browsers/chromium' } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, launchOptions: { executablePath: '/opt/pw-browsers/chromium' } } },
  ],
})
