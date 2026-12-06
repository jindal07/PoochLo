// Agent playback: a ring buffer of 24 kHz PCM that can be paused, resumed or
// emptied at once. The context runs at 24 kHz, so no resampling happens here.
//
// Messages in:  { type: 'audio', pcm: ArrayBuffer(Int16) }
//               { type: 'pause', id }   stop output now, keep what is buffered
//               { type: 'resume' }      carry on from where pause stopped
//               { type: 'flush', id }   drop everything buffered
// Messages out: { type: 'ack', cmd, id }      posted from the first render quantum that is silent
//               { type: 'state', playing }    audio started or stopped coming out
//               { type: 'level', rms }        output level, about 20 times a second

const BUFFER_SECONDS = 90

class PlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.size = sampleRate * BUFFER_SECONDS
    this.buf = new Float32Array(this.size)
    this.read = 0
    this.write = 0
    this.count = 0
    this.paused = false
    this.fadeOut = false
    this.playing = false
    this.pendingAck = null
    this.levelSum = 0
    this.levelN = 0

    this.port.onmessage = (e) => {
      const m = e.data
      if (m.type === 'audio') {
        const pcm = new Int16Array(m.pcm)
        for (let i = 0; i < pcm.length; i++) {
          this.buf[this.write] = pcm[i] / 0x8000
          this.write = (this.write + 1) % this.size
          if (this.count < this.size) this.count++
          else this.read = (this.read + 1) % this.size // full: overwrite the oldest sample
        }
      } else if (m.type === 'pause') {
        if (!this.paused) this.fadeOut = true
        this.paused = true
        this.pendingAck = { cmd: 'pause', id: m.id }
      } else if (m.type === 'resume') {
        this.paused = false
        this.fadeOut = false
      } else if (m.type === 'flush') {
        this.read = this.write = 0
        this.count = 0
        this.paused = false
        this.fadeOut = false
        this.pendingAck = { cmd: 'flush', id: m.id }
      }
    }
  }

  process(_inputs, outputs) {
    const out = outputs[0][0]
    const n = out.length
    let wrote = 0

    if (!this.paused || this.fadeOut) {
      // On pause, the first quantum fades to zero (about 5 ms) to avoid a click.
      const fading = this.fadeOut
      while (wrote < n && this.count > 0) {
        const gain = fading ? 1 - wrote / n : 1
        const s = this.buf[this.read] * gain
        out[wrote++] = s
        this.levelSum += s * s
        this.read = (this.read + 1) % this.size
        this.count--
      }
      this.fadeOut = false
    }
    this.levelN += n

    // The acknowledgement marks the first quantum rendered silent (or fading), so
    // the main thread's timestamp is the moment output actually stopped.
    if (this.pendingAck) {
      this.port.postMessage({ type: 'ack', cmd: this.pendingAck.cmd, id: this.pendingAck.id })
      this.pendingAck = null
    }

    const nowPlaying = wrote > 0 && !this.paused
    if (nowPlaying !== this.playing) {
      this.playing = nowPlaying
      this.port.postMessage({ type: 'state', playing: nowPlaying })
    }

    if (this.levelN >= sampleRate / 20) {
      this.port.postMessage({ type: 'level', rms: Math.sqrt(this.levelSum / this.levelN) })
      this.levelSum = 0
      this.levelN = 0
    }
    return true
  }
}

registerProcessor('poochlo-player', PlayerProcessor)
