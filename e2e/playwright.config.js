// E2E against a running HerdCall (default: the deployed free Render service).
// BASE_URL=https://herdcall.onrender.com CHROME=/usr/bin/chromium npx playwright test
import { defineConfig, devices } from '@playwright/test'

const chrome = process.env.CHROME
export default defineConfig({
  testDir: '.',
  testMatch: /.*\.spec\.js/,
  timeout: 60_000,
  workers: 1,
  retries: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.BASE_URL || 'https://herdcall.onrender.com',
    timezoneId: 'Europe/Dublin', // farm time; tz.spec.js checks a judge abroad (America/Los_Angeles) separately
    launchOptions: chrome ? { executablePath: chrome, args: ['--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server'] } : {},
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'], defaultBrowserType: 'chromium' }, testMatch: /(landing|a11y)\.spec\.js/ },
  ],
})
