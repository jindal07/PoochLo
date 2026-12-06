// In-browser barge-in measurement (spec §8.9, "browser-side measurement").
//   node scripts/bench-browser.mjs <mic files dir from bench/browser_clips.py> <results dir>
//
// Each run opens the app with Chrome's fake microphone playing one prepared file, starts the simulated
// agent (a synthetic voice, so no gateway is involved), and reads what the app itself measured:
// the local stop time when speech interrupts playback, and any false pauses on noise alone.
// The whole browser audio path is in play, including Chrome's noise suppression and the real Silero VAD.
// Writes browser.json for bench/report.py.
import { chromium } from 'playwright'
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

// Optional: --vad <positive threshold>,<min speech ms>  --name <output file stem>  --snrs 5,0 (speech files only at these levels)
const [dir, out, ...rest] = process.argv.slice(2)
const opt = (name) => (rest.includes(name) ? rest[rest.indexOf(name) + 1] : null)
const vad = opt('--vad')
const only = opt('--snrs')?.split(',')
const items = JSON.parse(readFileSync(resolve(dir, 'index.json'), 'utf8')).filter((i) => i.kind === 'noise' || !only || only.includes(String(i.snr)))
const tune = vad ? `&vadPos=${vad.split(',')[0]}&vadMin=${vad.split(',')[1]}` : ''
const base = process.env.BASE ?? 'http://localhost:5199'
const rows = []

for (const [i, item] of items.entries()) {
  const browser = await chromium.launch({
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${resolve(dir, item.file)}%noloop`],
  })
  const page = await browser.newPage({ viewport: { width: 1000, height: 700 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.addInitScript(() => localStorage.setItem('poochlo-settings', JSON.stringify({ state: { vadMode: 'B' }, version: 0 })))
  await page.goto(`${base}/?sim=1&scenario=bargetest${tune}`, { waitUntil: 'networkidle' })
  await page.locator('.start-btn').click()
  await page.waitForTimeout(item.kind === 'barge' ? 9500 : 14500)
  const s = await page.evaluate(() => {
    const st = window.__poochlo.session.getState()
    const agent = st.turns.find((t) => t.role === 'agent')
    return { audio: st.audio, local: st.bargeLocal, source: st.bargeLocalSource, misfires: st.vadMisfires, falsePauses: st.falseTriggers, interrupted: Boolean(agent?.interrupted) }
  })
  await browser.close()
  rows.push({ ...item, ...s, errors })
  process.stdout.write(`\r${i + 1}/${items.length}`)
}
process.stdout.write('\n')

const speech = rows.filter((r) => r.kind === 'barge')
const noise = rows.filter((r) => r.kind === 'noise')
const summary = {
  when: new Date().toISOString(),
  vad_override: vad ?? null,
  note: 'Simulated agent voice; Chrome fake microphone (no acoustic path, no microphone latency, no echo). Measures the app\'s own local stop time.',
  local_stop_ms: speech.flatMap((r) => r.local),
  speech_runs: speech.length,
  speech_interrupted: speech.filter((r) => r.interrupted).length,
  noise_runs: noise.length,
  noise_false_interruptions: noise.filter((r) => r.interrupted).length,
  noise_false_pauses: noise.reduce((a, r) => a + r.falsePauses, 0),
  rows,
}
writeFileSync(resolve(out, `${opt('--name') ?? 'browser'}.json`), JSON.stringify(summary, null, 1))
console.log(`speech over playback: ${summary.speech_interrupted}/${summary.speech_runs} interrupted; local stop ms: ${JSON.stringify(summary.local_stop_ms)}`)
console.log(`noise only: ${summary.noise_false_interruptions}/${summary.noise_runs} false interruptions, ${summary.noise_false_pauses} brief false pauses`)
