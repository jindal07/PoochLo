import type { ClientEvent, Lang, ServerEvent, VadMode } from '../protocol'

export interface ConnectOptions {
  techId: string
  role: 'technician' | 'supervisor'
  langHint: Lang | 'auto'
  vadMode: VadMode
  /** Who is on the line. Only 'app' and 'trial' sessions count in the results. */
  origin: 'app' | 'trial' | 'test'
  /** Trial sessions may look things up but not write to the CMMS by voice. */
  readOnly: boolean
}

/**
 * One live conversation. The real implementation is a WebSocket to the gateway
 * (ws.ts); the simulated one replays scripted scenarios (sim/simTransport.ts).
 * Components never touch a transport: they read the session store.
 */
export interface SessionTransport {
  readonly simulated: boolean
  connect(opts: ConnectOptions): Promise<void>
  close(): void
  send(ev: ClientEvent): void
  /** 16 kHz, 16-bit mono PCM in 20 ms frames. */
  sendAudio(frame: ArrayBuffer): void
  onEvent(cb: (ev: ServerEvent) => void): () => void
  /** 24 kHz, 16-bit mono PCM from the agent. */
  onAudio(cb: (pcm: ArrayBuffer) => void): () => void
  /** Stops the agent's current answer (touch fallback for a spoken interruption). */
  interrupt(): void
}

/** Shared, high-rate audio levels (0 to 1). Read in animation frames, never through React state. */
export const levels = {
  mic: 0,
  agent: 0,
  /** True while the audio engine is running: the levels are then real, and the simulator must not write them. */
  owned: false,
}
