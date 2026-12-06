// Screenshots of the Atlas CMMS web UI, signed in as the admin from ../.env (never printed).
//   node scripts/shoot-atlas.mjs <outDir>
import { chromium } from 'playwright'
import { readFileSync } from 'node:fs'

const env = Object.fromEntries(
  readFileSync(new URL('../../.env', import.meta.url), 'utf8').split('\n').filter((l) => /^[A-Z_]+=/.test(l)).map((l) => {
    const i = l.indexOf('=')
    return [l.slice(0, i), l.slice(i + 1).split(/\s+#/)[0].trim()]
  }),
)
const out = process.argv[2]
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 })
await p.goto(`${env.ATLAS_BASE_URL}/account/login`, { waitUntil: 'networkidle' })
await p.locator('input[name="email"], input[type="email"]').first().fill(env.ATLAS_USER)
await p.locator('input[type="password"]').first().fill(env.ATLAS_PASSWORD)
await p.locator('button[type="submit"]').first().click()
await p.waitForURL(/\/app\//, { timeout: 30000 })
for (const [name, path] of [['atlas-assets', '/app/assets'], ['atlas-parts', '/app/inventory/parts']]) {
  await p.goto(env.ATLAS_BASE_URL + path, { waitUntil: 'networkidle' })
  await p.waitForTimeout(2500)
  await p.screenshot({ path: `${out}/${name}.png` })
  console.log('shot', name, '→', new URL(p.url()).pathname)
}
// The list hides completed work orders by default; the seeded history is all completed.
await p.goto(env.ATLAS_BASE_URL + '/app/work-orders', { waitUntil: 'networkidle' })
await p.getByText('Open, In Progress, On Hold').first().click()
await p.getByRole('option', { name: /complete/i }).first().click().catch(() => p.getByText('Complete', { exact: true }).first().click())
await p.keyboard.press('Escape')
await p.waitForTimeout(3000)
await p.screenshot({ path: `${out}/atlas-work-orders.png` })
console.log('shot atlas-work-orders (completed included)')
// One seeded work order, opened, to show the visible SIMULATED footer:  node scripts/shoot-atlas.mjs <outDir> <workOrderId>
if (process.argv[3]) {
  await p.goto(`${env.ATLAS_BASE_URL}/app/work-orders/${process.argv[3]}`, { waitUntil: 'networkidle' })
  await p.waitForTimeout(3000)
  await p.screenshot({ path: `${out}/atlas-work-order-detail.png` })
  console.log('shot atlas-work-order-detail →', new URL(p.url()).pathname)
}
await b.close()
