// Screenshots for the README / Devpost: landing + dashboard (desktop, mobile) and the dashboard after the aha call.
// BASE_URL=https://herdcall.onrender.com CHROME=/usr/bin/chromium OUT=../docs/screens node screens.mjs
import { chromium } from '@playwright/test'
import { mkdirSync } from 'node:fs'

const BASE = (process.env.BASE_URL || 'https://herdcall.onrender.com').replace(/\/$/, '')
const OUT = process.env.OUT || 'screens'
mkdirSync(OUT, { recursive: true })
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server'] })
for (const [name, opts] of [['desktop', { viewport: { width: 1440, height: 900 } }], ['mobile', { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }]]) {
  const ctx = await browser.newContext({ ...opts, timezoneId: 'Europe/Dublin', reducedMotion: 'reduce' })
  const page = await ctx.newPage()
  await page.goto(BASE + '/', { waitUntil: 'load' }) // not networkidle: the live event stream keeps the network busy
  await page.waitForTimeout(1500)
  await page.screenshot({ path: `${OUT}/landing-${name}.png`, fullPage: name === 'mobile' })
  await page.goto(BASE + '/app', { waitUntil: 'load' })
  await page.waitForTimeout(1500)
  if (name === 'desktop') {
    await page.getByRole('button', { name: 'Ring HerdCall' }).click()
    await page.getByRole('status').filter({ hasText: /Listening/ }).first().waitFor({ timeout: 30000 })
    for (const line of ['Fifty-two got twenty mils of Pen and Strep, no, thirty', 'Yes']) {
      await page.getByLabel('Say something to HerdCall').fill(line)
      await page.getByRole('button', { name: 'Send' }).click()
      await page.waitForTimeout(3500)
    }
  }
  await page.screenshot({ path: `${OUT}/dashboard-${name}.png`, fullPage: name === 'mobile' })
  await ctx.close()
}
await browser.close()
console.log('screens written to', OUT)
