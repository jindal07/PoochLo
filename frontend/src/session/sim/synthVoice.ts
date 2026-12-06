// SIMULATED agent voice. A synthetic, speech-shaped sound (a buzz through two
// moving formant filters, in syllable-length bursts) so the real playback path
// and real barge-in can be exercised before the Gemini backend exists. It is
// not speech and carries no words.

const RATE = 24000

const VOWELS: [number, number][] = [
  [700, 1200],
  [400, 2000],
  [300, 870],
  [500, 1500],
  [640, 1700],
]

class Resonator {
  private b0 = 0
  private a1 = 0
  private a2 = 0
  private x1 = 0
  private x2 = 0
  private y1 = 0
  private y2 = 0

  tune(freq: number, q: number) {
    const w = (2 * Math.PI * freq) / RATE
    const alpha = Math.sin(w) / (2 * q)
    const a0 = 1 + alpha
    this.b0 = alpha / a0
    this.a1 = (-2 * Math.cos(w)) / a0
    this.a2 = (1 - alpha) / a0
  }

  step(x: number) {
    // Band-pass biquad: b1 = 0, b2 = -b0.
    const y = this.b0 * x - this.b0 * this.x2 - this.a1 * this.y1 - this.a2 * this.y2
    this.x2 = this.x1
    this.x1 = x
    this.y2 = this.y1
    this.y1 = y
    return y
  }
}

export class SynthVoice {
  private phase = 0
  private t = 0
  private f1 = new Resonator()
  private f2 = new Resonator()
  private segLeft = 0
  private segLen = 1
  private voiced = false
  private pitch = 120
  private seed = 7
  private syllablesToPause = 4

  private rand() {
    // Small deterministic generator, so every run sounds the same.
    this.seed = (this.seed * 1664525 + 1013904223) >>> 0
    return this.seed / 0xffffffff
  }

  private nextSegment() {
    if (this.voiced) {
      // A gap between syllables, or a longer pause between phrases.
      this.voiced = false
      this.syllablesToPause--
      const pause = this.syllablesToPause <= 0
      if (pause) this.syllablesToPause = 3 + Math.floor(this.rand() * 4)
      this.segLen = Math.round(RATE * (pause ? 0.2 + this.rand() * 0.15 : 0.03))
    } else {
      this.voiced = true
      const [a, b] = VOWELS[Math.floor(this.rand() * VOWELS.length)]
      this.f1.tune(a, 6)
      this.f2.tune(b, 8)
      this.pitch = 105 + this.rand() * 40
      this.segLen = Math.round(RATE * (0.14 + this.rand() * 0.09))
    }
    this.segLeft = this.segLen
  }

  /** The next `ms` milliseconds as 24 kHz, 16-bit mono PCM. */
  next(ms: number): ArrayBuffer {
    const n = Math.round((RATE * ms) / 1000)
    const out = new Int16Array(n)
    for (let i = 0; i < n; i++) {
      if (this.segLeft <= 0) this.nextSegment()
      let sample = 0
      if (this.voiced) {
        const f0 = this.pitch * (1 + 0.05 * Math.sin(2 * Math.PI * 4 * this.t))
        this.phase = (this.phase + f0 / RATE) % 1
        const buzz = 2 * this.phase - 1
        const done = this.segLen - this.segLeft
        const attack = Math.min(1, done / (RATE * 0.02))
        const release = Math.min(1, this.segLeft / (RATE * 0.04))
        sample = (this.f1.step(buzz) * 0.7 + this.f2.step(buzz) * 0.5) * attack * release * 1.6
      } else {
        this.f1.step(0)
        this.f2.step(0)
      }
      out[i] = Math.max(-1, Math.min(1, sample)) * 0x7fff * 0.5
      this.segLeft--
      this.t += 1 / RATE
    }
    return out.buffer
  }
}
