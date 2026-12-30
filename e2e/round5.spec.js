// Judge round 2 fixes, checked on the running site: units by form, product questions, the 7am follow-up.
import { test, expect } from '@playwright/test'
import { ring, say } from './helpers.js'

test('a tube is counted, never mils; the cow correction is a cow; register shows "1 tube"', async ({ page }) => {
  await page.goto('/app')
  await ring(page)
  const rb = await say(page, 'Put a tube of Cobactan into forty-eight, sorry, forty-nine')
  expect(rb).toMatch(/^Forty-nine, one tube of Cobactan\./)
  expect(rb).not.toMatch(/mils/i)
  const fixed = await say(page, 'no it was fifty')
  expect(fixed).toMatch(/Fifty, one tube of Cobactan/)
  expect(fixed).not.toMatch(/fifty mils/i)
  expect(await say(page, 'yes')).toMatch(/Saved/)
  const row = page.locator('#register tbody tr').first()
  await expect(row).toContainText('1 tube', { timeout: 10_000 })
  await expect(row).toContainText('50')
  const reg = await (await page.request.get('/api/register')).json()
  expect(reg[0]).toMatchObject({ animal: '50', unit: 'tube', quantity_ml: 1 })
  expect(reg[0].administered_by).not.toMatch(/^(me|I)$/i)
  expect(reg[0].supplier).toBeNull()
  expect(reg[0].to_complete).toContain('supplier')
})

test('how long is Ketofen is answered from the label table, no animal asked', async ({ page }) => {
  await page.goto('/')
  await ring(page)
  const a = await say(page, 'how long is Ketofen')
  expect(a).toMatch(/Ketofen: milk zero; meat four days/)
  expect(a).not.toMatch(/Which animal/)
})

test('read-back is short: cow, dose, product, milk and meat dates', async ({ page }) => {
  await page.goto('/')
  await ring(page)
  const rb = await say(page, 'Fifty-two got twenty mils of Pen and Strep, no, thirty')
  const body = rb.split(' Say yes')[0]
  expect(body.split(/\s+/).length).toBeLessThanOrEqual(22)
  expect(body).toMatch(/^Fifty-two, thirty mils of Pen and Strep\. Milk out till .+, label date, test first\. Meat clear .+\.$/)
})
