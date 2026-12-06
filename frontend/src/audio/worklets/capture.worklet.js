// Microphone capture: converts the context's audio to 16 kHz, 16-bit mono PCM
// and posts it in 20 ms frames (320 samples, 640 bytes), with the frame's RMS.
// Runs on the audio thread; plain JavaScript because worklets load as-is.

const TARGET_RATE = 16000
const FRAME_SAMPLES = 320

class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.ratio = sampleRate / TARGET_RATE
    this.frame = new Int16Array(FRAME_SAMPLES)
    this.fill = 0
    this.sumSq = 0
    // Resampler state, used only when the context is not already at 16 kHz.
    this.pos = 0
    this.prev = 0
    this.lp = 0
    // One-pole low-pass at about 7 kHz to limit aliasing before decimation.
    this.alpha = 1 - Math.exp((-2 * Math.PI * 7000) / sampleRate)
  }

  push(sample) {
    const s = Math.max(-1, Math.min(1, sample))
    this.frame[this.fill++] = s < 0 ? s * 0x8000 : s * 0x7fff
    this.sumSq += s * s
    if (this.fill === FRAME_SAMPLES) {
      const pcm = this.frame.slice().buffer
      this.port.postMessage({ pcm, rms: Math.sqrt(this.sumSq / FRAME_SAMPLES) }, [pcm])
      this.fill = 0
      this.sumSq = 0
    }
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0]
    if (!input) return true

    if (this.ratio === 1) {
      for (let i = 0; i < input.length; i++) this.push(input[i])
      return true
    }

    // Low-pass, then linear interpolation at the target rate. `pos` is the
    // read position in this block; index -1 is the last sample of the previous one.
    const n = input.length
    const filtered = new Float32Array(n)
    for (let i = 0; i < n; i++) {
      this.lp += this.alpha * (input[i] - this.lp)
      filtered[i] = this.lp
    }
    while (this.pos < n - 1) {
      const i = Math.floor(this.pos)
      const frac = this.pos - i
      const a = i < 0 ? this.prev : filtered[i]
      const b = filtered[i + 1]
      this.push(a + (b - a) * frac)
      this.pos += this.ratio
    }
    this.pos -= n
    this.prev = filtered[n - 1]
    return true
  }
}

registerProcessor('poochlo-capture', CaptureProcessor)
