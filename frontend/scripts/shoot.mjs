// Screenshots for design review: node scripts/shoot.mjs <outDir> [name=url@WxH ...]
import { chromium } from 'playwright'

const [outDir, ...shots] = process.argv.slice(2)
const base = process.env.BASE ?? 'http://localhost:5199'
const browser = await chromium.launch()

for (const spec of shots) {
  const name = spec.slice(0, spec.indexOf('='))
  const rest = spec.slice(spec.indexOf('=') + 1)
  const path = rest.slice(0, rest.lastIndexOf('@'))
  const size = rest.slice(rest.lastIndexOf('@') + 1)
  const [width, height] = size.split('x').map(Number)
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 2 })
  if (process.env.THEME) {
    const settings = JSON.stringify({ state: { theme: process.env.THEME }, version: 0 })
    await page.addInitScript((v) => localStorage.setItem('poochlo-settings', v), settings)
  }
  if (process.env.FULL) await page.emulateMedia({ reducedMotion: 'reduce' })
  page.on('console', (m) => m.type() === 'error' && console.log(`[${name}] console error:`, m.text()))
  page.on('pageerror', (e) => console.log(`[${name}] page error:`, e.message))
  await page.goto(base + path, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(Number(process.env.WAIT ?? 4500))
  await page.screenshot({ path: `${outDir}/${name}.png`, fullPage: Boolean(process.env.FULL) })
  await page.close()
  console.log('shot', name)
}
await browser.close()
