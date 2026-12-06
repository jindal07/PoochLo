// Drives a real session through the browser: WAV file as microphone, live gateway, real Gemini.
//   node scripts/test-live.mjs <mic.wav> [--mode A|B] [--seconds 40] [--shot out.png] [--gateway http://127.0.0.1:8080]
import { chromium } from 'playwright'
import { resolve } from 'node:path'

const args = process.argv.slice(2)
const opt = (name, fallback) => (args.includes(name) ? args[args.indexOf(name) + 1] : fallback)
const wav = resolve(args[0])
const mode = opt('--mode', 'B')
const seconds = Number(opt('--seconds', 40))
const gateway = opt('--gateway', 'http://127.0.0.1:8080')
const base = process.env.BASE ?? 'http://localhost:5199'

const browser = await chromium.launch({
  args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${wav}%noloop`],
})
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 })
const errors = []
page.on('pageerror', (e) => errors.push('page error: ' + e.message))
page.on('console', (m) => m.type() === 'error' && errors.push('console error: ' + m.text()))
await page.addInitScript((m) => localStorage.setItem('poochlo-settings', JSON.stringify({ state: { vadMode: m }, version: 0 })), mode)
await page.goto(`${base}/?origin=test&gateway=${encodeURIComponent(gateway)}`, { waitUntil: 'networkidle' })
const t0 = Date.now()
await page.locator('.start-btn').click()

const snap = () =>
  page.evaluate(() => {
    const s = window.__poochlo.session.getState()
    return {
      status: s.status, simulated: s.simulated, audio: s.audio, orb: s.orb, error: s.error, model: s.model,
      turns: s.turns.map((t) => ({ role: t.role, lang: t.lang, final: t.final, interrupted: Boolean(t.interrupted), text: t.text })),
      ttfa: s.ttfa, responseGap: s.responseGap, bargeLocal: s.bargeLocal, bargeServer: s.bargeServer, source: s.bargeLocalSource,
      misfires: s.vadMisfires, falseTriggers: s.falseTriggers,
    }
  })

let last = ''
const orbs = []
while (Date.now() - t0 < seconds * 1000) {
  const s = await snap()
  if (s.orb !== last) {
    orbs.push(`${((Date.now() - t0) / 1000).toFixed(1)}s ${s.orb}`)
    last = s.orb
  }
  await page.waitForTimeout(100)
}
const end = await snap()
if (args.includes('--shot')) await page.screenshot({ path: opt('--shot') })
await browser.close()

console.log(`mic: ${args[0].split('/').pop()}  mode ${mode}  status=${end.status} simulated=${end.simulated} model=${end.model} audio=${end.audio}${end.error ? '  ERROR: ' + end.error : ''}`)
console.log('orb: ' + orbs.join(' → '))
for (const t of end.turns) console.log(`  ${t.role === 'user' ? 'TECH ' : 'AGENT'} [${t.lang ?? '?'}]${t.interrupted ? ' (interrupted)' : ''} ${t.text.slice(0, 130)}`)
console.log(`first audio after end of speech, on device (ms): ${JSON.stringify(end.responseGap)}`)
console.log(`first audio after end-of-turn signal, gateway (ms): ${JSON.stringify(end.ttfa)}`)
console.log(`barge-in local stop (ms): ${JSON.stringify(end.bargeLocal)} source=${end.source}   server interrupt (ms): ${JSON.stringify(end.bargeServer)}`)
console.log(`short noises ignored: ${end.misfires}, paused-then-resumed: ${end.falseTriggers}`)
if (errors.length) console.log('errors:\n  ' + [...new Set(errors)].join('\n  '))
