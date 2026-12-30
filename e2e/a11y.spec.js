// axe-core WCAG 2.2 A/AA scan: zero serious or critical violations on the landing page and dashboard.
import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'

const axeSource = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8')

for (const path of ['/', '/app']) {
  test(`axe ${path}`, async ({ page }) => {
    await page.goto(path)
    await page.waitForTimeout(1500)
    await page.addScriptTag({ content: axeSource })
    const result = await page.evaluate(async () => await window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }))
    const bad = result.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
    console.log(`${path}: ${result.violations.length} violations (${bad.length} serious/critical), ${result.passes.length} passes`)
    for (const v of result.violations) console.log(` - [${v.impact}] ${v.id}: ${v.nodes.length} nodes · ${v.nodes[0]?.target}`)
    expect(bad).toEqual([])
  })
}
