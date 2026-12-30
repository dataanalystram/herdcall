// A judge abroad: with the browser in Los Angeles, the dashboard still shows farm (Europe/Dublin) time.
import { test, expect } from '@playwright/test'

test.use({ timezoneId: 'America/Los_Angeles' })

test('dashboard shows Dublin farm time for a browser in Los Angeles', async ({ page }) => {
  await page.goto('/app')
  const label = page.getByText(/farm time \d\d:\d\d/)
  await expect(label).toBeVisible()
  const shown = (await label.innerText()).match(/farm time (\d\d):(\d\d)/)
  const dublin = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Dublin', hour: '2-digit', minute: '2-digit', hour12: false })
    .format(new Date()).split(':')
  const diff = Math.abs((+shown[1] * 60 + +shown[2]) - (+dublin[0] * 60 + +dublin[1]))
  expect(Math.min(diff, 1440 - diff)).toBeLessThanOrEqual(2)
})
