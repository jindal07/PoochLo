// Camera through the real UI: Chrome's fake camera shows a printed tag, a WAV asks what is on camera.
//   node scripts/test-camera-live.mjs <mic.wav> <camera.mjpeg> <shot.png>
import { chromium } from 'playwright'
import { resolve } from 'node:path'
const [mic, cam, shot] = process.argv.slice(2)
const b = await chromium.launch({
  args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${resolve(mic)}%noloop`, `--use-file-for-fake-video-capture=${resolve(cam)}`],
})
const p = await b.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
const errs = []
p.on('pageerror', (e) => errs.push(e.message))
await p.goto('http://localhost:5199/?origin=test&gateway=' + encodeURIComponent('http://127.0.0.1:8080'), { waitUntil: 'networkidle' })
await p.locator('.start-btn').click()
await p.getByRole('button', { name: 'Turn camera on' }).click()
await p.waitForTimeout(22000)
const s = await p.evaluate(() => {
  const st = window.__poochlo.session.getState()
  return { cameraRead: st.cameraRead, asset: st.asset, frames: window.__poochlo.stats.cameraFrames, tools: st.tools.map((t) => t.name), agent: st.turns.filter((t) => t.role === 'agent').map((t) => t.text) }
})
console.log(JSON.stringify(s, null, 1))
await p.screenshot({ path: shot })
console.log('errors:', errs.length ? errs : 'none')
await b.close()
