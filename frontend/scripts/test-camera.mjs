// Checks the camera path with Chrome's fake camera: frames at 1 fps, 768 px wide JPEG.
import { chromium } from 'playwright'
const base = process.env.BASE ?? 'http://localhost:5199'
const browser = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
page.on('pageerror', (e) => console.log('page error:', e.message))
let width = null
await page.exposeFunction('__frameWidth', (w) => (width = w))
await page.goto(base + '/?scenario=bargetest', { waitUntil: 'networkidle' })
await page.locator('.start-btn').click()
await page.getByRole('button', { name: 'Turn camera on' }).click()
await page.waitForTimeout(5600)
const s = await page.evaluate(() => ({ ...window.__poochlo.stats }))
const tag = await page.locator('.cam__fps').textContent()
const gaps = s.cameraTimes.slice(1).map((t, i) => Math.round(t - s.cameraTimes[i]))
await page.getByRole('button', { name: 'Turn camera off' }).click()
await page.waitForTimeout(1500)
const after = await page.evaluate(() => window.__poochlo.stats.cameraFrames)
await browser.close()
console.log(`frames in ~5.6 s: ${s.cameraFrames}   gaps between frames (ms): ${JSON.stringify(gaps)}`)
console.log(`last frame: ${s.cameraLastBytes} bytes JPEG   on-screen tag: "${tag}"`)
console.log(`frames sent after camera turned off: ${after - s.cameraFrames}`)
