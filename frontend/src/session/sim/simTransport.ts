import type { ClientEvent, ServerEvent } from '../../protocol'
import { levels, type ConnectOptions, type SessionTransport } from '../transport'
import { SCENARIOS, type ScenarioId, type Step } from './scenarios'
import { SynthVoice } from './synthVoice'

class Halt extends Error {}

export interface SimOptions {
  /** Playback speed multiplier; screenshots use a high value. */
  speed?: number
  /** Freeze the scenario at this mark so one state can be inspected. */
  pauseAt?: string
  /** The audio engine is running: emit a synthetic agent voice and leave barge-in timing to the device. */
  audio?: boolean
}

/**
 * Replays a scripted conversation as the same events the gateway will send.
 * Every number it emits is scripted, and the UI shows a SIMULATED banner
 * whenever it is in use. With `audio` on it also emits a synthetic agent voice
 * so real playback and real barge-in can be exercised; it then reports no
 * barge-in figures of its own.
 */
export class SimTransport implements SessionTransport {
  readonly simulated = true
  private cbs = new Set<(ev: ServerEvent) => void>()
  private audioCbs = new Set<(pcm: ArrayBuffer) => void>()
  private audio: boolean
  private voice = new SynthVoice()
  private closed = false
  private runId = 0
  private speed: number
  private pauseAt?: string
  private touched = false
  private cancelledByTouch = false
  private interruptRequested = false
  private turnSeq = 0
  private callSeq = 0
  private levelTimer: number | null = null

  constructor(opts: SimOptions = {}) {
    this.speed = opts.speed ?? 1
    this.pauseAt = opts.pauseAt
    this.audio = opts.audio ?? false
  }

  async connect(opts: ConnectOptions) {
    await this.sleep(250, this.runId)
    this.emit({
      type: 'session',
      sessionId: `sim-${Date.now().toString(36)}`,
      vadMode: opts.vadMode,
      model: 'simulated',
      simulated: true,
    })
  }

  /** Starts a scenario on the open session, replacing any that is running. */
  play(id: ScenarioId) {
    const run = ++this.runId
    this.touched = false
    this.cancelledByTouch = false
    this.interruptRequested = false
    void this.run(SCENARIOS[id].steps, run).catch((e) => {
      if (!(e instanceof Halt)) throw e
    })
  }

  close() {
    this.closed = true
    this.runId++
    this.setLevels(0, 0)
  }

  send(ev: ClientEvent) {
    if (ev.type === 'action_confirm') this.touched = true
    if (ev.type === 'action_cancel') {
      this.touched = true
      this.cancelledByTouch = true
    }
  }

  sendAudio() {
    // The simulated agent does not listen.
  }

  interrupt() {
    this.interruptRequested = true
  }

  onEvent(cb: (ev: ServerEvent) => void) {
    this.cbs.add(cb)
    return () => this.cbs.delete(cb)
  }

  onAudio(cb: (pcm: ArrayBuffer) => void) {
    this.audioCbs.add(cb)
    return () => this.audioCbs.delete(cb)
  }

  /** Streams `totalMs` of synthetic voice a little faster than real time, as a server would. */
  private pumpVoice(totalMs: number) {
    let left = totalMs
    const id = window.setInterval(() => {
      if (left <= 0 || this.closed) {
        window.clearInterval(id)
        return
      }
      const ms = Math.min(100, left)
      left -= ms
      const pcm = this.voice.next(ms)
      this.audioCbs.forEach((cb) => cb(pcm))
    }, 80)
    return () => window.clearInterval(id)
  }

  private emit(ev: ServerEvent) {
    if (!this.closed) this.cbs.forEach((cb) => cb(ev))
  }

  private sleep(ms: number, run: number) {
    return new Promise<void>((resolve, reject) => {
      window.setTimeout(() => (this.closed || run !== this.runId ? reject(new Halt()) : resolve()), ms / this.speed)
    })
  }

  /** Freezes the scenario for good when the requested mark is reached. */
  private checkMark(mark: string | undefined) {
    if (mark && mark === this.pauseAt) {
      this.runId++
      throw new Halt()
    }
  }

  private setLevels(mic: number, agent: number) {
    if (this.levelTimer !== null) {
      window.clearInterval(this.levelTimer)
      this.levelTimer = null
    }
    // With the audio engine running, the meters show real levels.
    if (levels.owned) return
    levels.mic = 0
    levels.agent = 0
    if (mic === 0 && agent === 0) return
    // A speech-like envelope so the orb and the level meter have something to follow.
    let t = 0
    this.levelTimer = window.setInterval(() => {
      t += 0.09
      const wobble = 0.55 + 0.3 * Math.sin(t * 5.3) + 0.15 * Math.sin(t * 13.7)
      levels.mic = mic * Math.max(0.05, wobble)
      levels.agent = agent * Math.max(0.05, wobble)
    }, 60)
  }

  private async run(steps: Step[], run: number) {
    await this.sleep(400, run)
    for (const step of steps) {
      if (this.cancelledByTouch) break
      switch (step.k) {
        case 'wait':
          await this.sleep(step.ms, run)
          break

        case 'mark':
          this.checkMark(step.label)
          break

        case 'ev':
          this.emit(step.ev)
          break

        case 'user': {
          if (step.skipIfTouched && this.touched) break
          const turnId = `u${++this.turnSeq}`
          const words = step.text.split(' ')
          this.setLevels(0.8, 0)
          for (let i = 1; i <= words.length; i++) {
            this.emit({ type: 'transcript_in', turnId, text: words.slice(0, i).join(' '), final: false, lang: step.lang })
            if (i === Math.ceil(words.length / 2)) this.checkMark(step.mark)
            await this.sleep(step.ms / words.length, run)
          }
          this.setLevels(0, 0)
          this.emit({ type: 'transcript_in', turnId, text: step.text, final: true, lang: step.lang })
          break
        }

        case 'tool': {
          const callId = `c${++this.callSeq}`
          this.emit({ type: 'tool_call', callId, name: step.name, args: step.args })
          this.checkMark(step.mark)
          await this.sleep(step.ms, run)
          this.emit({ type: 'tool_result', callId, name: step.name, ok: true, durationMs: step.ms, summary: step.summary })
          break
        }

        case 'agent': {
          const turnId = `a${++this.turnSeq}`
          await this.sleep(step.ttfa, run)
          this.emit({ type: 'latency', turnId, ttfaMs: step.ttfa })
          this.emit({ type: 'agent_audio', turnId, state: 'start' })
          this.setLevels(0, 0.9)
          this.interruptRequested = false
          const words = step.text.split(' ')
          const stopVoice = this.audio ? this.pumpVoice(words.length * 190) : () => {}
          let cut = false
          try {
          for (let i = 1; i <= words.length; i++) {
            this.emit({ type: 'transcript_out', turnId, text: words.slice(0, i).join(' '), final: false, lang: step.lang })
            if (i === Math.min(words.length, 9)) this.checkMark(step.mark)
            await this.sleep(190, run)
            if (step.bargeAfterWords === i) {
              // Scripted spoken interruption. Its latencies are scripted too, so they are
              // left out when the device is timing real barge-ins.
              this.emit(
                this.audio
                  ? { type: 'interrupted', turnId }
                  : { type: 'interrupted', turnId, localMs: step.bargeLocalMs, serverMs: step.bargeServerMs },
              )
              cut = true
              break
            }
            if (this.interruptRequested) {
              // A tap on the interrupt control. No latency is reported: nothing was measured.
              this.emit({ type: 'interrupted', turnId })
              cut = true
              break
            }
          }
          } finally {
            stopVoice()
          }
          this.setLevels(0, 0)
          this.emit({ type: 'agent_audio', turnId, state: 'end' })
          if (cut) {
            await this.sleep(700, run)
          } else {
            this.emit({ type: 'transcript_out', turnId, text: step.text, final: true, lang: step.lang })
            this.emit({ type: 'turn_complete', turnId })
            await this.sleep(500, run)
          }
          break
        }
      }
    }

    if (this.cancelledByTouch) {
      this.emit({ type: 'action_cancelled', pendingId: 'sim', reason: 'user' })
      this.emit({ type: 'turn_complete', turnId: 'cancel' })
    }
  }
}
