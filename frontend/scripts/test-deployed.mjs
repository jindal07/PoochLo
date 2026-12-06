// Checks a deployed PoochLo from a real browser: the page must find its own gateway (not fall back to the
// simulator), open a voice session with the access code from the link, and get spoken audio back.
//   node scripts/test-deployed.mjs "<https://…/?code=…>" <mic.wav> [--seconds 40] [--shot out.png] [--phone]
// The session is marked origin=test, so it is never counted as a person using the app.
import { chromium, devices } from 'playwright'
import { resolve } from 'node:path'

const args = process.argv.slice(2)
const opt = (name, fallback) => (args.includes(name) ? args[args.indexOf(name) + 1] : fallback)
const link = new URL(args[0])
link.searchParams.set('origin', 'test')
const wav = resolve(args[1])
const seconds = Number(opt('--seconds', 40))

const browser = await chromium.launch({
  args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${wav}%noloop`],
})
const context = await browser.newContext(args.includes('--phone') ? { ...devices['Pixel 7'] } : { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 })
const page = await context.newPage()
const seen = { sockets: [], events: {}, audioFrames: 0, said: [], heard: [], model: null, closeCode: null, errors: [] }
page.on('pageerror', (e) => seen.errors.push('page error: ' + e.message))
page.on('websocket', (ws) => {
  seen.sockets.push(ws.url().replace(/code=[^&]+/, 'code=<hidden>'))
  ws.on('framereceived', ({ payload }) => {
    if (typeof payload !== 'string') return void seen.audioFrames++
    try {
      const ev = JSON.parse(payload)
      seen.events[ev.type] = (seen.events[ev.type] ?? 0) + 1
      if (ev.type === 'session') seen.model = ev.model
      if (ev.type === 'transcript_in' && ev.final) seen.heard.push(ev.text)
      if (ev.type === 'transcript_out' && ev.final !== false) seen.said.push(ev.text)
      if (ev.type === 'error') seen.errors.push('gateway: ' + ev.message)
    } catch {}
  })
  ws.on('close', () => (seen.closed = true))
})

await page.goto(link.toString(), { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const simulatedBanner = await page.locator('text=SIMULATED').count()
await page.locator('.start-btn').click()
await page.waitForTimeout(seconds * 1000)
if (opt('--shot')) await page.screenshot({ path: opt('--shot') })
const simulatedAfter = await page.locator('text=SIMULATED').count()
await browser.close()

const checks = {
  'page found its gateway (no SIMULATED label)': simulatedBanner === 0 && simulatedAfter === 0,
  'voice socket opened to the same host over wss': seen.sockets.some((u) => u.startsWith(`wss://${link.host}/ws/live`)),
  'session started on the live model': Boolean(seen.model),
  'the question was heard': seen.heard.length > 0,
  'spoken audio came back': seen.audioFrames > 20,
  'no errors': seen.errors.length === 0,
}
console.log(JSON.stringify({ model: seen.model, events: seen.events, audioFrames: seen.audioFrames, heard: seen.heard, said: seen.said.join(' ').slice(0, 300), errors: seen.errors }, null, 1))
for (const [name, ok] of Object.entries(checks)) console.log(ok ? 'PASS ' : 'FAIL ', name)
process.exit(Object.values(checks).every(Boolean) ? 0 : 1)
