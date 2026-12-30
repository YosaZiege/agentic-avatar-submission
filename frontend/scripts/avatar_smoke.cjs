/* Avatar visual smoke test.
 *
 * Requires the dev server (npm run dev) and a Playwright browser:
 *   npx playwright install chromium
 *   node scripts/avatar_smoke.cjs
 *
 * Optional: BASE_URL=https://... EXPRESSION=happy SPEAKING=1 node scripts/avatar_smoke.cjs
 */
const { chromium } = require('playwright')

const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'
const EXPRESSION = process.env.EXPRESSION || 'happy'
const SPEAKING = process.env.SPEAKING || '1'
const OUT = process.env.OUT || 'smoke-avatar.png'

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', (err) => errors.push(String(err)))
  await page.goto(`${BASE_URL}/?expression=${EXPRESSION}&speaking=${SPEAKING}`, {
    waitUntil: 'networkidle',
  })
  await page.waitForTimeout(4000)
  await page.locator('.avatar-view').screenshot({ path: OUT })
  console.log(`screenshot -> ${OUT}`)
  console.log('page errors:', errors.length ? errors : 'none')
  await browser.close()
  if (errors.length) process.exit(1)
})()
