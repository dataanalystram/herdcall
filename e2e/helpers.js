import { expect } from '@playwright/test'

export async function lastAgentLine(page) {
  const bubbles = page.locator('section[aria-label="Call simulator"] ol li div')
  // the bubble also holds a screen-reader speaker prefix ("HerdCall: ") and a latency line ("173 ms")
  return (await bubbles.last().innerText()).replace(/^\s*(HerdCall|You):\s*/, '').replace(/\s*\d+ ms\s*$/, '').trim()
}

/** Say a line on the simulator phone and wait for HerdCall's complete reply (the line-state pill returns to Listening). */
export async function say(page, text) {
  const before = await page.locator('section[aria-label="Call simulator"] ol li').count()
  await page.getByLabel('Say something to HerdCall').fill(text)
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.locator('section[aria-label="Call simulator"] ol li')).toHaveCount(before + 2, { timeout: 20_000 })
  await expect(page.getByRole('status').filter({ hasText: /Listening|Call ended/ }).first()).toBeVisible({ timeout: 20_000 })
  return lastAgentLine(page)
}

export async function ring(page, name = 'Ring HerdCall') {
  await page.getByRole('button', { name }).click()
  await expect(page.getByRole('status').filter({ hasText: /Listening/ }).first()).toBeVisible({ timeout: 30_000 })
  return lastAgentLine(page)
}
