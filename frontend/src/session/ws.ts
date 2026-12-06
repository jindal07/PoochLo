import type { ClientEvent, ServerEvent } from '../protocol'
import { useSettings } from './settings'
import type { ConnectOptions, SessionTransport } from './transport'

/**
 * WebSocket transport to the live gateway: binary frames are audio, text frames
 * are JSON events. The gateway arrives in Stage D; until then this is unused and
 * the app runs on the simulated transport.
 */
export class WsTransport implements SessionTransport {
  readonly simulated = false
  private ws: WebSocket | null = null
  private eventCbs = new Set<(ev: ServerEvent) => void>()
  private audioCbs = new Set<(pcm: ArrayBuffer) => void>()
  private baseUrl: string

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl
  }

  connect(opts: ConnectOptions): Promise<void> {
    const url = new URL('/ws/live', this.baseUrl)
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    url.searchParams.set('tech_id', opts.techId)
    url.searchParams.set('role', opts.role)
    url.searchParams.set('lang_hint', opts.langHint)
    url.searchParams.set('vad_mode', opts.vadMode)
    url.searchParams.set('origin', opts.origin)
    if (opts.readOnly) url.searchParams.set('read_only', '1')
    const code = useSettings.getState().accessCode
    if (code) url.searchParams.set('code', code)

    return new Promise((resolve, reject) => {
      const ws = new WebSocket(url)
      ws.binaryType = 'arraybuffer'
      this.ws = ws
      ws.onopen = () => resolve()
      ws.onerror = () => reject(new Error(`Could not reach the gateway at ${url.host}`))
      ws.onclose = (e) =>
        this.emit({
          type: 'error',
          message: e.code === 4401 ? 'This deployment needs an access code. Open the link you were given, or enter the code in Settings.' : 'Connection to the gateway closed',
        })
      ws.onmessage = (msg) => {
        if (msg.data instanceof ArrayBuffer) {
          this.audioCbs.forEach((cb) => cb(msg.data))
          return
        }
        try {
          this.emit(JSON.parse(msg.data) as ServerEvent)
        } catch {
          // A malformed frame is dropped; the next event carries the state forward.
        }
      }
    })
  }

  close() {
    if (this.ws) {
      this.ws.onclose = null
      this.ws.close()
      this.ws = null
    }
  }

  send(ev: ClientEvent) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(ev))
  }

  sendAudio(frame: ArrayBuffer) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(frame)
  }

  interrupt() {
    this.send({ type: 'interrupt' })
  }

  onEvent(cb: (ev: ServerEvent) => void) {
    this.eventCbs.add(cb)
    return () => this.eventCbs.delete(cb)
  }

  onAudio(cb: (pcm: ArrayBuffer) => void) {
    this.audioCbs.add(cb)
    return () => this.audioCbs.delete(cb)
  }

  private emit(ev: ServerEvent) {
    this.eventCbs.forEach((cb) => cb(ev))
  }
}
