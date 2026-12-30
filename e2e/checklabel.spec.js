// Judge round 2, defect A: logging an unknown product (JUDGES.md step 4) blanked /app for that browser.
// The dashboard must keep drawing every panel with a check-label row (null meat date), also after a reload.
import { test, expect } from '@playwright/test'
import { ring, say } from './helpers.js'

test('unknown product saved as check label: /app still renders every panel, also after reload', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(/Farm/)
  await ring(page)
  const ask = await say(page, 'Forty-four got ten mils of Zorbaflex')
  expect(ask).toMatch(/won't guess/i)
  await say(page, 'save it')
  const saved = await say(page, 'yes')
  expect(saved).toMatch(/Saved/i)
  const check = async () => {
    await expect(page.locator('#register')).toBeVisible()
    await expect(page.locator('#register tbody tr').first()).toContainText('Zorbaflex', { timeout: 10_000 })
    await expect(page.locator('#calendar')).toContainText(/check label/i)
    await expect(page.locator('#today')).toBeVisible()
    await expect(page.locator('#live')).toBeVisible()
    await expect(page.locator('#calls')).toBeVisible()
    await expect(page.getByTestId('panel-error')).toHaveCount(0)
  }
  await check()
  await page.reload()
  await check()
  expect(errors).toEqual([])
})

test('/app?reset=1 resets this browser\'s herd and draws the dashboard', async ({ page }) => {
  await page.goto('/app?reset=1')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(/Farm/)
  await expect(page).toHaveURL(/\/app$/)
  await expect(page.locator('#register')).toBeVisible()
})
