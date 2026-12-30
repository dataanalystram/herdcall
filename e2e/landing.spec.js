import { test, expect } from '@playwright/test'

test('landing: headline, 7 am section with live brief, facts with sources, no console errors', async ({ page }) => {
  const errors = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('The farm register that rings you at seven.')
  await expect(page.getByRole('heading', { name: /calls you first/ })).toBeVisible()
  await expect(page.locator('blockquote').first()).toContainText(/Morning|Nothing due/, { timeout: 10_000 })
  for (const src of ['irishexaminer.com', 'assets.gov.ie', 'teagasc.ie']) await expect(page.locator(`a[href*="${src}"]`)).toHaveCount(1)
  await expect(page.getByRole('link', { name: /inspection pack/i })).toHaveAttribute('href', '/api/audit-pack.pdf')
  await page.screenshot({ path: `test-results/landing-${test.info().project.name}.png`, fullPage: true })
  expect(errors).toEqual([])
})

test('hero call shows exactly what the agent says now (function as depicted)', async ({ page }) => {
  await page.goto('/')
  const hero = page.locator('figure ol[aria-label^="Example call"] li')
  await expect(hero.nth(1)).toContainText(/Fifty-two, thirty mils of Pen and Strep\./, { timeout: 15_000 })
  const heroLine = (await hero.nth(1).innerText()).replace(/^\s*HerdCall\s*/i, '').trim()
  const { ring, say } = await import('./helpers.js')
  await ring(page)
  const live = await say(page, 'Fifty-two got twenty mils of Pen and Strep, no, thirty.')
  expect(live).toBe(heroLine)
})
