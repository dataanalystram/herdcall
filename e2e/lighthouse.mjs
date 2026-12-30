// Lighthouse (performance, accessibility, best practices, SEO) for desktop and mobile.
// BASE_URL=https://herdcall.onrender.com CHROME=/usr/bin/chromium node lighthouse.mjs
import lighthouse from 'lighthouse'
import { launch } from 'chrome-launcher'
import { writeFileSync, mkdirSync } from 'node:fs'

const url = (process.env.BASE_URL || 'https://herdcall.onrender.com') + '/'
const chrome = await launch({ chromePath: process.env.CHROME, chromeFlags: ['--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server'] })
mkdirSync('lighthouse', { recursive: true })
const out = {}
for (const formFactor of (process.env.FORM ? [process.env.FORM] : ['desktop', 'mobile'])) {
  const config = formFactor === 'desktop'
    ? { extends: 'lighthouse:default', settings: { formFactor: 'desktop', screenEmulation: { mobile: false, width: 1350, height: 940, deviceScaleFactor: 1, disabled: false }, throttlingMethod: 'simulate', throttling: { rttMs: 40, throughputKbps: 10240, cpuSlowdownMultiplier: 1 } } }
    : { extends: 'lighthouse:default' }
  const r = await lighthouse(url, { port: chrome.port, output: 'json', onlyCategories: ['performance', 'accessibility', 'best-practices', 'seo'] }, config)
  out[formFactor] = Object.fromEntries(Object.entries(r.lhr.categories).map(([k, v]) => [k, Math.round(v.score * 100)]))
  out[formFactor].lcp_ms = Math.round(r.lhr.audits['largest-contentful-paint'].numericValue)
  out[formFactor].cls = r.lhr.audits['cumulative-layout-shift'].numericValue
  writeFileSync(`lighthouse/${formFactor}.json`, JSON.stringify(out[formFactor], null, 2))
}
await chrome.kill()
console.log(JSON.stringify(out, null, 2))
