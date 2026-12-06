// Records the demo take: drives the real app in Chromium, speaks the technician's lines into its microphone
// over a continuous machine-noise bed, and captures the screen, both audio paths and every gateway event.
//
//   node scripts/record-demo.mjs --url "<app link, with ?code= for a deployed app>" [--out ../demo/out/raw] [--no-camera] [--only s01,s02]
//
// STATUS (6 Dec 2026): unfinished. Short probes work, but both full takes stopped hearing the technician right after
// the camera scene, and the cause was not found. No demo video has been produced with it. See PROGRESS.md.
//
// Inputs come from `demo/make_audio.py` (demo/out/audio). The speech is SYNTHETIC and the noise is SIMULATED
// (a recorded machine bed mixed in digitally); nothing here is a measurement of a person in a plant.
// The session is marked origin=test so it is never counted as a person using the app.
//
// How the microphone is faked: the page's getUserMedia is replaced with a WebAudio stream we control, so a
// line can be spoken when the conversation is ready for it (Chrome's file-as-microphone flag cannot wait).
// That stream skips the browser's noise suppression, so the app hears the noise raw: harder than a real mic.
import { chromium } from 'playwright'
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

const args = process.argv.slice(2)
const opt = (name, fallback) => (args.includes(name) ? args[args.indexOf(name) + 1] : fallback)
const AUDIO = resolve(import.meta.dirname, '../../demo/out/audio')
const OUT = resolve(opt('--out', resolve(import.meta.dirname, '../../demo/out/raw')))
const link = new URL(opt('--url', 'http://127.0.0.1:8080/'))
link.searchParams.set('origin', 'test')
const useCamera = !args.includes('--no-camera')
const only = opt('--only')?.split(',')
const W = 1440, H = 810, FPS = 30
const noVideo = args.includes('--no-video')
const nth = Number(opt('--nth', 2)), quality = Number(opt('--quality', 88)), preset = opt('--preset', 'ultrafast')
mkdirSync(OUT, { recursive: true })

const index = JSON.parse(readFileSync(resolve(AUDIO, 'index.json'), 'utf8'))
const b64 = (name) => readFileSync(resolve(AUDIO, name)).toString('base64')
const env = Object.fromEntries(
  readFileSync(resolve(import.meta.dirname, '../../.env'), 'utf8').split('\n').filter((l) => /^[A-Z_]+=/.test(l)).map((l) => {
    const i = l.indexOf('=')
    return [l.slice(0, i), l.slice(i + 1).split(/\s+#/)[0].trim()]
  }),
)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// ───────────── in the page: fake microphone, audio taps, recorders ─────────────
function pageSetup() {
  const NativeAC = window.AudioContext
  const epoch = () => performance.timeOrigin + performance.now()
  const D = (window.__demo = { buffers: {}, recStart: {}, audible: [], speaking: false, lastLoud: 0 })
  const own = new WeakSet()
  const taps = new WeakMap()
  let mic, micOut, mixCtx, agentBus, recs

  // Anything the app plays to the speakers is also sent to our recorder.
  const connect = AudioNode.prototype.connect
  AudioNode.prototype.connect = function (dest, ...rest) {
    if (dest instanceof AudioDestinationNode && !own.has(this.context) && mixCtx) {
      let tap = taps.get(this.context)
      if (!tap) {
        tap = this.context.createMediaStreamDestination()
        taps.set(this.context, tap)
        mixCtx.createMediaStreamSource(tap.stream).connect(agentBus)
      }
      connect.call(this, tap)
    }
    return connect.call(this, dest, ...rest)
  }

  const realGum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
  navigator.mediaDevices.getUserMedia = async (c) => (c && c.audio && !c.video ? micOut.stream.clone() : realGum(c))

  const decode = async (ctx, base64) => ctx.decodeAudioData(Uint8Array.from(atob(base64), (ch) => ch.charCodeAt(0)).buffer)

  D.init = async (noiseB64) => {
    mic = new NativeAC({ sampleRate: 48000 })
    mixCtx = new NativeAC({ sampleRate: 48000 })
    own.add(mic)
    own.add(mixCtx)
    await Promise.all([mic.resume(), mixCtx.resume()])
    micOut = mic.createMediaStreamDestination()
    const noise = mic.createBufferSource()
    noise.buffer = await decode(mic, noiseB64)
    noise.loop = true
    connect.call(noise, micOut)
    noise.start()

    agentBus = mixCtx.createGain()
    const agentOut = mixCtx.createMediaStreamDestination()
    const analyser = mixCtx.createAnalyser()
    analyser.fftSize = 1024
    connect.call(agentBus, agentOut)
    connect.call(agentBus, analyser)
    const buf = new Float32Array(analyser.fftSize)
    setInterval(() => {
      analyser.getFloatTimeDomainData(buf)
      let sum = 0
      for (const v of buf) sum += v * v
      const loud = Math.sqrt(sum / buf.length) > 0.003
      const t = epoch()
      if (loud) D.lastLoud = t
      const speaking = loud || t - D.lastLoud < 350
      if (speaking !== D.speaking) {
        D.speaking = speaking
        D.audible.push({ t: speaking ? t : D.lastLoud, on: speaking })
      }
    }, 30)

    recs = { mic: new MediaRecorder(micOut.stream, { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 128000 }), agent: new MediaRecorder(agentOut.stream, { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 128000 }) }
    for (const [name, rec] of Object.entries(recs)) {
      rec.chunks = []
      rec.ondataavailable = (e) => rec.chunks.push(e.data)
      rec.onstart = () => (D.recStart[name] = epoch())
      rec.start(1000)
    }
  }
  D.load = async (id, base64) => (D.buffers[id] = await decode(mic, base64))
  D.play = (id) => {
    const src = mic.createBufferSource()
    src.buffer = D.buffers[id]
    connect.call(src, micOut)
    src.start(mic.currentTime + 0.05)
    return { start: epoch() + 50, seconds: src.buffer.duration }
  }
  D.quietMs = () => (D.speaking ? 0 : epoch() - D.lastLoud)
  D.stop = async () => {
    const out = { recStart: D.recStart, audible: D.audible }
    for (const [name, rec] of Object.entries(recs)) {
      await new Promise((done) => {
        rec.onstop = done
        rec.stop()
      })
      const blob = new Blob(rec.chunks, { type: 'audio/webm' })
      out[name] = await new Promise((done) => {
        const fr = new FileReader()
        fr.onload = () => done(String(fr.result).split(',')[1])
        fr.readAsDataURL(blob)
      })
    }
    return out
  }
}

// ───────────── browser and screen capture ─────────────
const camera = resolve(OUT, 'tag.mjpeg')
if (useCamera) {
  // Chrome's fake camera plays this file: the printed-tag test image, held still.
  await new Promise((done) =>
    spawn('ffmpeg', ['-y', '-loglevel', 'error', '-loop', '1', '-i', resolve(import.meta.dirname, '../../backend/tests/fixtures/tag_c2_e47.jpg'), '-t', '4', '-r', '10', '-vf', 'scale=1280:960', '-c:v', 'mjpeg', '-q:v', '3', camera]).on('exit', done),
  )
}
const browser = await chromium.launch({
  args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', ...(useCamera ? [`--use-file-for-fake-video-capture=${camera}`] : [])],
})
const context = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, permissions: ['microphone', 'camera'] })
await context.addInitScript(pageSetup)
const page = await context.newPage()

const T = { events: [], plays: [], marks: [], errors: [] }
const mark = (name, extra = {}) => {
  T.marks.push({ t: Date.now(), name, ...extra })
  console.log(`[${((Date.now() - (T.videoStart ?? Date.now())) / 1000).toFixed(1).padStart(6)}] ${name}`, Object.keys(extra).length ? JSON.stringify(extra).slice(0, 160) : '')
}
const busy = new Set()
let lastWs = Date.now()
page.on('pageerror', (e) => T.errors.push(e.message))
page.on('websocket', (ws) => {
  ws.on('framereceived', ({ payload }) => {
    if (typeof payload !== 'string') return
    const ev = JSON.parse(payload)
    lastWs = Date.now()
    T.events.push({ t: lastWs, dir: 'in', ...ev })
    if (ev.type === 'tool_call') busy.add(ev.callId)
    if (ev.type === 'tool_result') busy.delete(ev.callId)
    if (ev.type === 'transcript_in' && ev.final) console.log('          TECH :', ev.text)
    if (ev.type === 'transcript_out' && ev.final !== false) console.log('          AGENT:', ev.text.slice(0, 200))
    if (ev.type === 'tool_result') console.log(`          tool  ${ev.name}: ${ev.summary ?? ''}`)
    if (ev.type === 'error') console.log('          ERROR:', ev.message)
  })
  ws.on('framesent', ({ payload }) => {
    if (typeof payload !== 'string') return
    const ev = JSON.parse(payload)
    if (ev.type !== 'image') T.events.push({ t: Date.now(), dir: 'out', ...ev })
  })
})

const ffmpeg = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg', '-i', '-', '-c:v', 'libx264', '-preset', preset, '-crf', '12', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', resolve(OUT, 'video.mp4')])
ffmpeg.stderr.on('data', (d) => process.stderr.write(d))
const encoded = new Promise((done) => ffmpeg.on('exit', done))
let frame = null, written = 0, capturing = true
const cdp = await context.newCDPSession(page)
cdp.on('Page.screencastFrame', ({ data, sessionId }) => {
  frame = Buffer.from(data, 'base64')
  if (!T.videoStart) T.videoStart = Date.now()
  cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {})
})
// A fixed 30 frames a second: whatever the screen last showed is written until it changes.
const pump = setInterval(() => {
  if (!frame || !capturing) return
  const due = Math.floor(((Date.now() - T.videoStart) * FPS) / 1000) + 1
  for (; written < due; written++) ffmpeg.stdin.write(frame)
}, 10)

// ───────────── the conversation ─────────────
const events = (type, since = 0) => T.events.filter((e) => e.type === type && e.t >= since)
async function settle(since, { timeout = 80000, quiet = 2200 } = {}) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeout) {
    await sleep(150)
    const done = events('turn_complete', since).length > 0 || events('interrupted', since).length > 0
    if (done && busy.size === 0 && Date.now() - lastWs > quiet && (await page.evaluate(() => window.__demo.quietMs())) > 900) return true
  }
  mark('settle timed out')
  return false
}
async function say(id, { wait = true, retry = true } = {}) {
  const line = index.lines.find((l) => l.id === id)
  const p = await page.evaluate((x) => window.__demo.play(x), id)
  T.plays.push({ id, ...p, lang: line.lang, en: line.en, text: line.text })
  mark(`say ${id}`, { en: line.en })
  await sleep(p.seconds * 1000 + 1600)
  // In this much noise a short line can go undetected. A person would simply say it again; so does the script, once.
  if (retry && !T.events.some((e) => e.dir === 'out' && e.type === 'activity_start' && e.t >= p.start - 300)) {
    mark(`not heard, saying ${id} again`)
    T.plays[T.plays.length - 1].unheard = true
    return say(id, { wait, retry: false })
  }
  if (wait) await settle(p.start)
  return p
}
/** Waits until the agent has been audibly speaking for `ms` in one stretch, after `since`. */
async function speakingFor(ms, since, timeout = 45000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeout) {
    await sleep(100)
    const run = await page.evaluate((s) => {
      const d = window.__demo
      const last = d.audible[d.audible.length - 1]
      return d.speaking && last && last.on && last.t >= s ? performance.timeOrigin + performance.now() - last.t : 0
    }, since)
    if (run >= ms) return true
  }
  return false
}
const want = (id) => !only || only.includes(id)

if (!noVideo) await cdp.send('Page.startScreencast', { format: 'jpeg', quality, everyNthFrame: nth })
await page.goto(link.toString(), { waitUntil: 'networkidle' })
await page.evaluate((n) => window.__demo.init(n), b64('noise.wav'))
for (const l of index.lines) await page.evaluate(([id, data]) => window.__demo.load(id, data), [l.id, b64(l.file)])
await sleep(1500)
mark('ready')

let executed = null
const probe = opt('--probe')?.split(',')
try {
  if (probe) {
    // Detection check: say each line with nothing else going on and report whether the app's speech detector opened a turn.
    await page.locator('.start-btn').click()
    await sleep(4000)
    for (const id of probe) {
      const p = await say(id, { wait: false, retry: false })
      await sleep(2500)
      const heard = T.events.some((e) => e.dir === 'out' && e.type === 'activity_start' && e.t >= p.start - 300)
      console.log(`   ${id}: ${heard ? 'detected' : 'NOT detected'}`)
      await settle(p.start, { timeout: heard ? 40000 : 1000 })
    }
    throw new Error('probe finished')
  }
  // Shift 1 ───────────────────────────────────────────────
  await page.locator('.start-btn').click()
  mark('session 1 start')
  await sleep(3500) // the speech detector loads on first start
  if (useCamera && want('s01')) {
    await page.getByRole('button', { name: 'Turn camera on' }).click()
    mark('camera on')
    await sleep(2500)
    const first = await say('s01')
    // The agent is told to confirm what it read before acting on it. If it already went on to the history, no "yes" is needed.
    if (!events('tool_result', first.start).some((e) => e.name === 'get_asset_history')) await say('s02')
    await page.getByRole('button', { name: 'Turn camera off' }).click().catch(() => {})
    mark('camera off')
  }
  if (want('s03')) {
    const p = await say('s03', { wait: false })
    // Barge-in: wait for the agent to be well into reading the steps, then talk over it.
    const t0 = Date.now()
    while (Date.now() - t0 < 30000 && !events('tool_result', p.start).some((e) => e.name === 'get_procedure')) await sleep(100)
    const into = await speakingFor(3200, events('tool_result', p.start).find((e) => e.name === 'get_procedure')?.t ?? p.start)
    mark('barge-in', { agentWasSpeaking: into })
    await say('s04')
  }
  for (const id of ['s05', 's06', 's07']) if (want(id)) await say(id)
  executed = events('action_executed').pop() ?? null
  if (executed) mark('work order executed', { cmmsId: executed.cmmsId })
  for (const id of ['s08', 's09', 's10', 's11']) if (want(id)) await say(id)
  await sleep(800)
  await page.getByRole('button', { name: 'End session' }).click()
  mark('session 1 end')
  await sleep(2500)

  // Shift 2 ───────────────────────────────────────────────
  if (want('s12')) {
    await page.locator('.start-btn').click()
    mark('session 2 start')
    await sleep(3000)
    await say('s12')
    await sleep(800)
    await page.getByRole('button', { name: 'End session' }).click()
    mark('session 2 end')
    await sleep(1500)
  }
} catch (e) {
  mark('FAILED', { error: String(e).slice(0, 300) })
}

// ───────────── wrap up ─────────────
T.audioStop = Date.now()
const audio = await page.evaluate(() => window.__demo.stop())
capturing = false
clearInterval(pump)
await cdp.send('Page.stopScreencast').catch(() => {})
ffmpeg.stdin.end()
await encoded
for (const name of ['mic', 'agent']) writeFileSync(resolve(OUT, `${name}.webm`), Buffer.from(audio[name], 'base64'))
Object.assign(T, { recStart: audio.recStart, audible: audio.audible, frames: written, fps: FPS, size: [W, H], url: link.origin, snrDb: index.snr_db, bed: index.bed })

// The work order as Atlas itself shows it, for the split-screen shot.
if (executed?.cmmsUrl) {
  try {
    const atlas = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 2 })
    await atlas.goto(`${env.ATLAS_BASE_URL}/account/login`, { waitUntil: 'networkidle' })
    await atlas.locator('input[name="email"], input[type="email"]').first().fill(env.ATLAS_USER)
    await atlas.locator('input[type="password"]').first().fill(env.ATLAS_PASSWORD)
    await atlas.locator('button[type="submit"]').first().click()
    await atlas.waitForURL(/\/app\//, { timeout: 30000 })
    await atlas.goto(`${env.ATLAS_BASE_URL}/app/work-orders`, { waitUntil: 'networkidle' })
    await atlas.waitForTimeout(3000)
    await atlas.screenshot({ path: resolve(OUT, 'atlas-list.png') })
    await atlas.goto(executed.cmmsUrl, { waitUntil: 'networkidle' })
    await atlas.waitForTimeout(3500)
    await atlas.screenshot({ path: resolve(OUT, 'atlas-detail.png') })
    T.atlas = { cmmsId: executed.cmmsId, url: executed.cmmsUrl }
    console.log('atlas screenshots saved')
  } catch (e) {
    console.log('atlas screenshot failed:', String(e).slice(0, 200))
  }
}
await browser.close()
writeFileSync(resolve(OUT, 'timeline.json'), JSON.stringify(T))
console.log(`\nframes ${written} (${(written / FPS).toFixed(1)} s) | events ${T.events.length} | page errors: ${T.errors.length ? T.errors.join(' | ') : 'none'}`)
console.log('tools:', T.events.filter((e) => e.type === 'tool_result').map((e) => e.name).join(', '))
