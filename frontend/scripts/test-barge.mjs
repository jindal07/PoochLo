// Drives the real audio path with a WAV file as the microphone.
//   node scripts/test-barge.mjs <mic.wav> [--mode A|B] [--seconds 15]
// Opens the barge-in test scenario (a long synthetic agent answer), taps Start,
// and reports what the device measured. Chrome's fake capture device has no
// microphone latency and no echo path, so this checks the pipeline, not a room.
import { chromium } from 'playwright'
import { resolve } from 'node:path'

const args = process.argv.slice(2)
const wav = resolve(args[0])
const mode = args.includes('--mode') ? args[args.indexOf('--mode') + 1] : 'B'
const seconds = args.includes('--seconds') ? Number(args[args.indexOf('--seconds') + 1]) : 15
const base = process.env.BASE ?? 'http://localhost:5199'

const browser = await chromium.launch({
  args: [
    '--use-fake-device-for-media-stream',
    '--use-fake-ui-for-media-stream',
    `--use-file-for-fake-audio-capture=${wav}%noloop`,
  ],
})
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 })
const errors = []
page.on('pageerror', (e) => errors.push('page error: ' + e.message))
page.on('console', (m) => m.type() === 'error' && errors.push('console error: ' + m.text()))
await page.addInitScript((m) => localStorage.setItem('poochlo-settings', JSON.stringify({ state: { vadMode: m }, version: 0 })), mode)

await page.goto(base + '/?scenario=bargetest', { waitUntil: 'networkidle' })
const t0 = Date.now()
await page.locator('.start-btn').click()

const snap = () =>
  page.evaluate(() => {
    const s = window.__poochlo.session.getState()
    const agent = s.turns.find((t) => t.role === 'agent')
    return {
      status: s.status,
      audio: s.audio,
      orb: s.orb,
      bargeLocal: s.bargeLocal,
      source: s.bargeLocalSource,
      misfires: s.vadMisfires,
      falseTriggers: s.falseTriggers,
      agentWords: agent ? agent.text.split(' ').length : 0,
      agentInterrupted: Boolean(agent?.interrupted),
      stats: { ...window.__poochlo.stats },
    }
  })

let last = ''
let startedAt = null
const timeline = []
while (Date.now() - t0 < seconds * 1000) {
  const s = await snap()
  if (s.status === 'live' && startedAt === null) startedAt = Date.now()
  const key = `${s.status}/${s.orb}/${s.bargeLocal.length}/${s.misfires}`
  if (key !== last) {
    timeline.push(`  t=${((Date.now() - t0) / 1000).toFixed(1)}s  ${s.status}  orb=${s.orb}  barge=${JSON.stringify(s.bargeLocal)}  misfires=${s.misfires}`)
    last = key
  }
  await page.waitForTimeout(100)
}
const end = await snap()
if (args.includes('--shot')) await page.screenshot({ path: args[args.indexOf('--shot') + 1] })
await browser.close()

const span = (end.stats.lastFrameAt - end.stats.firstFrameAt) / 1000
console.log(`mic file: ${args[0].split('/').pop()}   VAD mode ${mode}`)
console.log(timeline.join('\n'))
console.log('result:')
console.log(`  audio engine:        ${end.audio}`)
console.log(`  agent interrupted:   ${end.agentInterrupted} (after ${end.agentWords} words of 111)`)
console.log(`  local barge-in ms:   ${JSON.stringify(end.bargeLocal)}  source=${end.source}`)
console.log(`  short noises ignored: ${end.misfires}, of which paused-then-resumed: ${end.falseTriggers}`)
console.log(`  mic frames delivered: ${end.stats.micFrames} (${end.stats.micBytes} bytes, ${end.stats.oddFrames} not 640 bytes)` + (span > 0 ? `, ${(end.stats.micFrames / span).toFixed(1)} frames/s over ${span.toFixed(1)} s` : ''))
console.log(`  activity signals:    ${JSON.stringify(end.stats.activity)}`)
if (errors.length) console.log('errors:\n  ' + [...new Set(errors)].join('\n  '))
