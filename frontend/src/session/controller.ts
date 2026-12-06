import type { AudioEngine } from '../audio/engine'
import { useSettings } from './settings'
import { SimTransport } from './sim/simTransport'
import type { ScenarioId } from './sim/scenarios'
import { useSession } from './store'
import type { SessionTransport } from './transport'
import { WsTransport } from './ws'

// The one place that owns the transport and the audio engine. Pages call these
// functions; they never see whether the session is simulated or live.

let transport: SessionTransport | null = null
let engine: AudioEngine | null = null
let interruptedTimer: number | null = null

// The audio engine pulls in the speech detector and its runtime, so it is loaded
// separately from the first paint. The Live page starts the download as soon as
// it mounts, so it is normally ready by the time anyone taps Start.
let engineModule: Promise<typeof import('../audio/engine')> | null = null

export function preloadAudio() {
  engineModule ??= import('../audio/engine')
  return engineModule
}

/** Counters for the scripted browser tests: what the capture path actually produced. */
/** Estimated end of the technician's last utterance, until the answer's first audio arrives. */
let speechEndedAt: number | null = null
/** Estimated start of the speech that interrupted the agent, until the server confirms the interruption. */
let bargeOnsetAt: number | null = null
/** The agent turn now being spoken, so device timings can be filed against it. */
let agentTurnId: string | null = null

export interface SessionOverrides {
  techId?: string
  origin?: 'app' | 'trial' | 'test'
  readOnly?: boolean
}

const stats = {
  micFrames: 0,
  micBytes: 0,
  oddFrames: 0,
  firstFrameAt: 0,
  lastFrameAt: 0,
  activity: [] as string[],
  cameraFrames: 0,
  cameraLastBytes: 0,
  cameraTimes: [] as number[],
}

function query() {
  return new URLSearchParams(window.location.search)
}

/** URL switches for design review and screenshots: ?speed=6&pauseAt=proposed */
function simOptions() {
  const q = query()
  const speed = Number(q.get('speed'))
  return { speed: speed > 0 ? speed : 1, pauseAt: q.get('pauseAt') ?? undefined }
}

/**
 * Real microphone and playback are on by default. `?audio=0` turns them off;
 * an auto-started session (no tap, so the browser would block audio anyway)
 * stays silent unless `?audio=1` is given.
 */
function wantAudio() {
  const q = query()
  if (q.get('audio') === '0') return false
  if (q.has('autostart')) return q.get('audio') === '1'
  return true
}

/** The gateway to talk to. `?gateway=http://localhost:8080` overrides Settings; `?sim=1` forces the simulator. */
function gatewayUrl() {
  const q = query()
  if (q.get('sim') === '1') return ''
  const s = useSettings.getState()
  const explicit = (q.get('gateway') ?? s.gatewayUrl).trim()
  return explicit || (s.sameOriginGateway ? window.location.origin : '')
}

export function isSimulatedMode() {
  return gatewayUrl() === ''
}

/** Base URL for the gateway's REST endpoints; empty when simulated. */
export function gatewayBase() {
  return gatewayUrl().replace(/\/$/, '')
}

/** After "stopped" has shown briefly, go back to listening for what the technician says next. */
function showInterruptedBriefly() {
  if (interruptedTimer !== null) window.clearTimeout(interruptedTimer)
  interruptedTimer = window.setTimeout(() => {
    if (useSession.getState().orb === 'interrupted') useSession.getState().set({ orb: 'listening' })
  }, 900)
}

async function createEngine(simulated: boolean) {
  const { vadMode } = useSettings.getState()
  const { AudioEngine } = await preloadAudio()
  return new AudioEngine(vadMode, {
    onFrame: (frame) => {
      stats.micFrames++
      stats.micBytes += frame.byteLength
      if (frame.byteLength !== 640) stats.oddFrames++
      stats.lastFrameAt = performance.now()
      if (!stats.firstFrameAt) stats.firstFrameAt = stats.lastFrameAt
      transport?.sendAudio(frame)
    },

    onActivity: (kind, endedAt) => {
      stats.activity.push(kind)
      transport?.send({ type: kind === 'start' ? 'activity_start' : 'activity_end' })
      speechEndedAt = kind === 'end' ? (endedAt ?? null) : null
      if (!simulated) {
        // The device heard it first: show it without waiting for the server's echo.
        const s = useSession.getState()
        if (kind === 'start') s.set({ orb: 'listening' })
        else if (s.orb === 'listening') s.set({ orb: 'thinking' })
      }
    },

    onBargeIn: (localMs, onsetAt) => {
      bargeOnsetAt = simulated ? null : onsetAt
      const s = useSession.getState()
      if (localMs !== null) {
        s.set({ bargeLocal: [...s.bargeLocal, localMs], bargeLocalSource: 'measured' })
        transport?.send({ type: 'metric', name: 'barge_in_local', ms: localMs, turnId: agentTurnId ?? undefined })
      }
      // Playback has already stopped on this device; show it without waiting for the server.
      useSession.getState().set({ orb: 'interrupted' })
      showInterruptedBriefly()
      // Live, the activity signal (mode B) or the server's own VAD (mode A) interrupts the model.
      // The simulator has no ears, so it is told directly.
      if (simulated) transport?.interrupt()
    },

    onMisfire: (duringPlayback) => {
      const s = useSession.getState()
      s.set({
        vadMisfires: s.vadMisfires + 1,
        falseTriggers: s.falseTriggers + (duringPlayback ? 1 : 0),
      })
    },
  })
}

export async function startSession(scenario?: ScenarioId, overrides: SessionOverrides = {}) {
  const store = useSession.getState()
  if (store.status === 'connecting' || store.status === 'live') return
  const settings = useSettings.getState()
  const { role, langHint, vadMode } = settings
  const techId = overrides.techId ?? settings.techId
  // Scripted browser tests add ?origin=test so they are never counted as a person using the app.
  const origin = query().get('origin') === 'test' ? 'test' : (overrides.origin ?? 'app')
  const readOnly = overrides.readOnly ?? false
  const simulated = isSimulatedMode()
  speechEndedAt = null
  bargeOnsetAt = null
  agentTurnId = null

  store.resetSession()
  store.set({ status: 'connecting', simulated })

  // Audio first, while the tap that started the session still counts as a user gesture.
  if (wantAudio()) {
    let e: AudioEngine | null = null
    try {
      e = await createEngine(simulated)
      await e.start()
      engine = e
      useSession.getState().set({ audio: 'on' })
    } catch {
      await e?.stop()
      engine = null
      if (!simulated) {
        useSession.getState().set({ status: 'error', error: 'PoochLo needs the microphone. Allow it and try again.' })
        return
      }
      // The scripted conversation can still be watched without a microphone.
      useSession.getState().set({ audio: 'unavailable' })
    }
  }

  const t: SessionTransport = simulated
    ? new SimTransport({ ...simOptions(), audio: engine !== null })
    : new WsTransport(gatewayUrl())
  transport = t

  t.onAudio((pcm) => {
    if (speechEndedAt !== null && !simulated) {
      // What the technician actually waits: from when they stopped talking to the answer arriving here.
      const s = useSession.getState()
      const gap = Math.round(performance.now() - speechEndedAt)
      s.set({ responseGap: [...s.responseGap, gap] })
      t.send({ type: 'metric', name: 'response_gap', ms: gap, turnId: agentTurnId ?? undefined })
      speechEndedAt = null
    }
    engine?.play(pcm)
  })
  t.onEvent((ev) => {
    if (ev.type === 'agent_audio' && ev.state === 'start') {
      agentTurnId = ev.turnId
      engine?.beginAgentTurn()
    }
    if (ev.type === 'interrupted') {
      // Idempotent: the local barge-in has usually flushed already.
      engine?.dropCurrentTurn()
      showInterruptedBriefly()
      if (bargeOnsetAt !== null && !simulated) {
        // Speech onset on this device to the server's confirmation arriving back (spec §8.1).
        const s = useSession.getState()
        const ms = Math.round(performance.now() - bargeOnsetAt)
        s.set({ bargeServer: [...s.bargeServer, ms] })
        t.send({ type: 'metric', name: 'barge_in_server', ms, turnId: ev.turnId })
      }
      bargeOnsetAt = null
    }
    useSession.getState().apply(ev)
  })

  try {
    await t.connect({ techId, role, langHint, vadMode, origin, readOnly })
    if (t instanceof SimTransport && scenario) t.play(scenario)
  } catch (e) {
    transport = null
    await engine?.stop()
    engine = null
    useSession.getState().set({
      status: 'error',
      audio: 'off',
      error: e instanceof Error ? e.message : 'Could not start the session',
    })
  }
}

export function playScenario(id: ScenarioId) {
  if (transport instanceof SimTransport) {
    engine?.dropCurrentTurn()
    useSession.getState().set({ action: null, sources: [], debrief: { state: 'idle' }, cameraRead: null })
    transport.play(id)
  }
}

export function endSession() {
  transport?.close()
  transport = null
  void engine?.stop()
  engine = null
  useSession.getState().set({ status: 'idle', orb: 'idle', muted: false, cameraOn: false, audio: 'off' })
}

/** Touch fallback for a spoken interruption. */
export function interrupt() {
  engine?.dropCurrentTurn()
  transport?.interrupt()
}

export function confirmAction() {
  const a = useSession.getState().action
  if (a?.phase === 'pending') transport?.send({ type: 'action_confirm', pendingId: a.pendingId })
}

export function cancelAction() {
  const a = useSession.getState().action
  if (a?.phase === 'pending') transport?.send({ type: 'action_cancel', pendingId: a.pendingId })
}

export function toggleMute() {
  const s = useSession.getState()
  engine?.setMuted(!s.muted)
  s.set({ muted: !s.muted })
}

export function toggleCamera() {
  const s = useSession.getState()
  s.set({ cameraOn: !s.cameraOn })
}

/** One camera frame (base64 JPEG, no data-URL prefix), sent at most once a second while the camera is on. */
export function sendCameraFrame(jpegBase64: string) {
  stats.cameraFrames++
  stats.cameraLastBytes = Math.round((jpegBase64.length * 3) / 4)
  stats.cameraTimes.push(performance.now())
  transport?.send({ type: 'image', data: jpegBase64 })
}

// Read-only handle for the scripted browser tests in scripts/.
if (import.meta.env.DEV) {
  ;(window as unknown as { __poochlo: unknown }).__poochlo = { session: useSession, stats }
}
