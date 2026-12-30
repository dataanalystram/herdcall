// AC15: the simulator completes the 15-second aha script end to end against the deployed URL.
// AC8/AC11: nothing saved before yes; milk wording says "label date" and never "safe".
import { test, expect } from '@playwright/test'
import { ring, say } from './helpers.js'

test('aha call: correction, read-back with label date, confirm, saved in the register', async ({ page }) => {
  const request = page.request // shares the page's cookie, so it reads this browser's own demo herd
  const before = (await (await request.get('/api/register')).json()).length
  await page.goto('/')
  await page.getByRole('button', { name: 'Speak (microphone)' }).isVisible().catch(() => {})
  const hello = await ring(page)
  expect(hello).toMatch(/HerdCall here/)
  expect(hello).toMatch(/I'm an AI/)
  const readBack = await say(page, 'Fifty-two got twenty mils of Pen and Strep, no, thirty')
  expect(readBack).toMatch(/Thirty mils/i)
  expect(readBack).toMatch(/fifty-two/i)
  expect(readBack).toMatch(/label date/i)
  expect(readBack).not.toMatch(/\bsafe\b/i)
  expect(readBack).toMatch(/press one|say yes/i)
  // not saved yet
  expect((await (await request.get('/api/register')).json()).length).toBe(before)
  const saved = await say(page, 'Yes')
  expect(saved).toMatch(/Saved/i)
  const reg = await (await request.get('/api/register')).json()
  expect(reg.length).toBe(before + 1)
  expect(reg[0]).toMatchObject({ animal: '52', quantity_ml: 30, voided: false })
  expect(reg[0].milk_withdrawal_ends).toBeTruthy()
  expect(reg[0].meat_withdrawal_ends).toBeTruthy()
  // round trip shown to the user
  await expect(page.getByText(/ms to first word/)).toBeVisible()
})

test('keypad 1 confirms, barge-in is accepted', async ({ page }) => {
  await page.goto('/')
  await ring(page)
  await say(page, 'Forty-four got ten mils of Pen and Strep')
  await page.getByRole('button', { name: 'Keypad' }).click()
  await page.getByRole('button', { name: 'Press 1' }).click()
  await expect(page.locator('section[aria-label="Call simulator"]')).toContainText(/Saved/i, { timeout: 20_000 })
})
