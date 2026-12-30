// AC16: the dashboard shows the new record within seconds of confirmation (SSE), with transcript, protocol log and latency.
import { test, expect } from '@playwright/test'
import { ring, say } from './helpers.js'

test('live dashboard: transcript, protocol log, latency, record inks in, audit pack', async ({ page }) => {
  const request = page.request // shares the page's cookie, so it reads this browser's own demo herd
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(/Farm/)
  await expect(page.getByText(/farm time \d\d:\d\d/)).toBeVisible()
  await ring(page)
  await say(page, 'Forty-seven got twelve mils of Pen and Strep')
  const t0 = Date.now()
  await say(page, 'Yes')
  const live = page.locator('#live')
  await expect(live).toContainText('Forty-seven got twelve mils', { timeout: 10_000 })
  const register = page.locator('#register tbody tr').first()
  await expect(register).toContainText('47', { timeout: 5_000 })
  await expect(register).toContainText('12 ml')
  expect(Date.now() - t0).toBeLessThan(5_000)
  await expect(page.locator('#live')).toContainText(/p50 \d+/)
  await page.getByRole('tab', { name: 'Protocol log' }).click()
  await expect(live).toContainText('"type":"prompt"')
  await expect(live).toContainText('"type":"text"')
  const pdf = await request.get('/api/audit-pack.pdf')
  expect(pdf.headers()['content-type']).toBe('application/pdf')
  expect((await pdf.body()).subarray(0, 5).toString()).toBe('%PDF-')
})
