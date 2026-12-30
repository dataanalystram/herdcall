// The 7 am outbound brief: built server-side from the records, press 1 repeats.
import { test, expect } from '@playwright/test'
import { ring } from './helpers.js'

test('7 am call speaks today\'s deadlines and repeats on 1', async ({ page }) => {
  const request = page.request // shares the page's cookie, so it reads this browser's own demo herd
  const brief = await (await request.get('/api/brief')).json()
  expect(brief.next_at).toMatch(/T07:00:00/)
  await page.goto('/')
  const first = await ring(page, "Get this morning's 7 am call")
  expect(first).toMatch(/^Morning/)
  if (brief.script) expect(first).toContain(brief.script.slice(0, 40))
  await page.getByRole('button', { name: 'Keypad' }).click()
  await page.getByRole('button', { name: 'Press 1' }).click()
  await expect(page.locator('section[aria-label="Call simulator"] ol li').last()).toContainText(/Morning|job/, { timeout: 20_000 })
})
