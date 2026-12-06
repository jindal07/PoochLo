import { MicVAD } from '@ricky0123/vad-web'
import type { VadMode } from '../protocol'
import { levels } from '../session/transport'
import captureUrl from './worklets/capture.worklet.js?url&no-inline'
import playerUrl from './worklets/player.worklet.js?url&no-inline'

// Browser audio for one session:
//   mic -> 16 kHz PCM frames (20 ms)           -> onFrame
//   agent PCM (24 kHz) -> ring buffer -> speaker, with pause / resume / flush
//   Silero VAD on the same mic stream          -> local barge-in and activity signals
//
// Barge-in is two-step, so a noise blip costs nothing:
//   1. Speech onset while the agent is audible: playback PAUSES at once.
//   2a. Speech lasts past `minSpeechMs`: the buffer is flushed and the
//       interruption is reported (and, in mode B, the turn is opened).
//   2b. It was a blip (VAD misfire): playback RESUMES where it stopped.
//
// What `localMs` measures: from the VAD reporting speech to the first silent
// render quantum, plus one VAD frame (the detector needs a whole frame before
// it can report) and the output latency the browser reports. It cannot include
// the microphone's own input latency, which the page has no way to observe.

/** Silero v5 analyses 512 samples at 16 kHz per frame. */
const VAD_FRAME_MS = 32

export const VAD_TUNING = {
  model: 'v5' as const,
  // Raised from 0.5 / 0.35 on 6 Dec after real CNC noise falsely interrupted the agent in the browser
  // (bench/results/2026-12-06/TUNING.md). Provisional: chosen on synthetic speech, to be re-checked
  // on native-speaker recordings.
  positiveSpeechThreshold: 0.7,
  negativeSpeechThreshold: 0.55,
  /** Speech shorter than this is treated as a misfire. */
  minSpeechMs: 250,
  /**
   * Silence needed before the turn is considered over. Every millisecond here is added to the
   * response time in mode B, and too little splits a sentence at a breath. Tuned in Stage H.
   */
  redemptionMs: 450,
  preSpeechPadMs: 300,
}

/** Tuning overrides for the benchmark sweep: ?vadPos=0.7&vadMin=350. Not for normal use. */
function tuning() {
  const q = new URLSearchParams(window.location.search)
  const pos = Number(q.get('vadPos'))
  const min = Number(q.get('vadMin'))
  const positive = pos > 0 && pos < 1 ? pos : VAD_TUNING.positiveSpeechThreshold
  return {
    ...VAD_TUNING,
    positiveSpeechThreshold: positive,
    // The library's authors keep the negative threshold 0.15 below the positive one.
    negativeSpeechThreshold: pos > 0 && pos < 1 ? Math.max(0.05, positive - 0.15) : VAD_TUNING.negativeSpeechThreshold,
    minSpeechMs: min > 0 ? min : VAD_TUNING.minSpeechMs,
  }
}

/** Frames kept so the start of an utterance is not lost while it is being confirmed (mode B). */
const PREROLL_FRAMES = Math.ceil((VAD_TUNING.minSpeechMs + 350) / 20)

export interface EngineCallbacks {
  /** 16 kHz, 16-bit mono PCM, 20 ms. In mode B only frames inside a confirmed utterance are delivered. */
  onFrame(frame: ArrayBuffer): void
  /**
   * Confirmed speech began or ended. In mode B these open and close the turn; in mode A they are timing only.
   * For 'end', `speechEndedAt` is the estimated moment the technician stopped (performance.now() scale).
   */
  onActivity(kind: 'start' | 'end', speechEndedAt?: number): void
  /**
   * Confirmed speech over agent audio. `localMs` is null if the pause was never acknowledged.
   * `onsetAt` is the estimated start of that speech (performance.now() scale).
   */
  onBargeIn(localMs: number | null, onsetAt: number): void
  /** Speech onset that turned out to be a blip. `duringPlayback` is the false-trigger case that matters. */
  onMisfire(duringPlayback: boolean): void
}

interface PendingBarge {
  id: number
  tDetect: number
  localMs: number | null
}

function rmsToLevel(rms: number) {
  if (rms <= 0) return 0
  const db = 20 * Math.log10(rms)
  return Math.max(0, Math.min(1, (db + 60) / 54))
}

export class AudioEngine {
  private stream: MediaStream | null = null
  private captureCtx: AudioContext | null = null
  private playerCtx: AudioContext | null = null
  private player: AudioWorkletNode | null = null
  private vad: MicVAD | null = null
  private cb: EngineCallbacks
  private mode: VadMode

  private muted = false
  private playing = false
  private dropAudio = false
  private pending: PendingBarge | null = null
  private seq = 0
  private speechActive = false
  private preroll: ArrayBuffer[] = []

  constructor(mode: VadMode, cb: EngineCallbacks) {
    this.mode = mode
    this.cb = cb
  }

  async start() {
    // Both contexts are created and resumed before the first await: Safari only
    // lets audio start from inside the tap that asked for it.
    // Capture: asking for a 16 kHz context lets the browser do the resampling;
    // if it refuses, the worklet resamples from whatever rate it gets.
    try {
      this.captureCtx = new AudioContext({ sampleRate: 16000 })
    } catch {
      this.captureCtx = new AudioContext()
    }
    // Playback at the model's native 24 kHz.
    this.playerCtx = new AudioContext({ sampleRate: 24000, latencyHint: 'interactive' })
    void this.captureCtx.resume()
    void this.playerCtx.resume()

    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    })

    await this.captureCtx.audioWorklet.addModule(captureUrl)
    const source = this.captureCtx.createMediaStreamSource(this.stream)
    const capture = new AudioWorkletNode(this.captureCtx, 'poochlo-capture', { numberOfInputs: 1, numberOfOutputs: 0 })
    capture.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => this.handleFrame(e.data.pcm, e.data.rms)
    source.connect(capture)

    await this.playerCtx.audioWorklet.addModule(playerUrl)
    this.player = new AudioWorkletNode(this.playerCtx, 'poochlo-player', { numberOfInputs: 0, outputChannelCount: [1] })
    this.player.port.onmessage = (e) => this.handlePlayerMessage(e.data)
    this.player.connect(this.playerCtx.destination)
    levels.owned = true

    const assets = `${import.meta.env.BASE_URL}vad/`
    const stream = this.stream
    this.vad = await MicVAD.new({
      ...tuning(),
      baseAssetPath: assets,
      onnxWASMBasePath: assets,
      startOnLoad: false,
      // Share our microphone stream, and never let the VAD stop its tracks.
      getStream: async () => stream,
      pauseStream: async () => {},
      resumeStream: async () => stream,
      onSpeechStart: () => this.handleSpeechStart(),
      onSpeechRealStart: () => this.handleSpeechConfirmed(),
      onVADMisfire: () => this.handleMisfire(),
      onSpeechEnd: () => this.handleSpeechEnd(),
    })
    await this.vad.start()

    await Promise.all([this.captureCtx.resume(), this.playerCtx.resume()])
  }

  async stop() {
    levels.owned = false
    levels.mic = 0
    levels.agent = 0
    await this.vad?.destroy().catch(() => {})
    this.vad = null
    this.player?.disconnect()
    this.player = null
    this.stream?.getTracks().forEach((t) => t.stop())
    this.stream = null
    await Promise.all([this.captureCtx?.close().catch(() => {}), this.playerCtx?.close().catch(() => {})])
    this.captureCtx = null
    this.playerCtx = null
  }

  setMuted(muted: boolean) {
    this.muted = muted
    if (muted) {
      levels.mic = 0
      if (this.speechActive) this.handleSpeechEnd()
    }
  }

  /** Queue agent audio (24 kHz, 16-bit mono). Dropped while an interrupted turn is still arriving. */
  play(pcm: ArrayBuffer) {
    if (this.dropAudio || !this.player) return
    const copy = pcm.slice(0)
    this.player.port.postMessage({ type: 'audio', pcm: copy }, [copy])
  }

  /** Empty the playback buffer (idempotent). Called on local barge-in and on the server's `interrupted`. */
  flush() {
    this.player?.port.postMessage({ type: 'flush', id: ++this.seq })
  }

  /** A new agent turn is starting: accept its audio again. */
  beginAgentTurn() {
    this.dropAudio = false
  }

  /** The agent's turn was interrupted: ignore whatever is still in flight from it. */
  dropCurrentTurn() {
    this.dropAudio = true
    this.flush()
  }

  private get outputLatencyMs() {
    const ctx = this.playerCtx
    if (!ctx) return 0
    return (ctx.outputLatency || ctx.baseLatency || 0) * 1000
  }

  private handleFrame(pcm: ArrayBuffer, rms: number) {
    if (this.muted) return
    levels.mic = rmsToLevel(rms)

    if (this.mode === 'A') {
      this.cb.onFrame(pcm)
      return
    }
    // Mode B: only confirmed speech reaches the gateway, with enough lead-in to cover its onset.
    if (this.speechActive) {
      this.cb.onFrame(pcm)
    } else {
      this.preroll.push(pcm)
      if (this.preroll.length > PREROLL_FRAMES) this.preroll.shift()
    }
  }

  private handlePlayerMessage(m: { type: string; playing?: boolean; rms?: number; cmd?: string; id?: number }) {
    if (m.type === 'state') {
      this.playing = Boolean(m.playing)
      if (!this.playing) levels.agent = 0
    } else if (m.type === 'level') {
      levels.agent = rmsToLevel(m.rms ?? 0)
    } else if (m.type === 'ack' && m.cmd === 'pause' && this.pending && m.id === this.pending.id) {
      this.pending.localMs = Math.round(performance.now() - this.pending.tDetect + VAD_FRAME_MS + this.outputLatencyMs)
    }
  }

  private handleSpeechStart() {
    if (this.muted) return
    if (this.playing && this.player) {
      const id = ++this.seq
      this.pending = { id, tDetect: performance.now(), localMs: null }
      this.player.port.postMessage({ type: 'pause', id })
    }
  }

  private handleSpeechConfirmed() {
    if (this.muted) return
    if (this.pending) {
      const { localMs, tDetect } = this.pending
      this.pending = null
      this.dropCurrentTurn()
      this.cb.onBargeIn(localMs, tDetect - VAD_FRAME_MS)
    }
    this.speechActive = true
    this.cb.onActivity('start')
    if (this.mode === 'B') {
      for (const f of this.preroll) this.cb.onFrame(f)
      this.preroll = []
    }
  }

  private handleMisfire() {
    const duringPlayback = this.pending !== null
    if (this.pending) {
      this.pending = null
      this.player?.port.postMessage({ type: 'resume' })
    }
    if (!this.muted) this.cb.onMisfire(duringPlayback)
  }

  private handleSpeechEnd() {
    if (this.speechActive) {
      this.speechActive = false
      // The VAD reports the end only after `redemptionMs` of silence.
      this.cb.onActivity('end', performance.now() - VAD_TUNING.redemptionMs)
    }
  }
}
