import { create } from 'zustand'
import type { ActionItem, FixNote, Lang, OrbState, ServerEvent, Source, VadMode } from '../protocol'

export interface Turn {
  id: string
  role: 'user' | 'agent'
  text: string
  final: boolean
  lang?: Lang
  interrupted?: boolean
}

export interface ToolRun {
  callId: string
  name: string
  args: Record<string, unknown>
  status: 'running' | 'ok' | 'error'
  durationMs?: number
  summary?: string
}

export type ActionState =
  | { phase: 'pending'; pendingId: string; readback: string; items: ActionItem[]; expiresAt: number; totalS: number }
  | { phase: 'executed'; pendingId: string; items: ActionItem[]; cmmsId: string; cmmsUrl?: string; summary: string }
  | { phase: 'cancelled'; pendingId: string; reason: 'user' | 'expired' | 'superseded' }

export interface LotoState {
  status: 'required' | 'confirmed'
  confirmedAt?: number
}

export type DebriefState =
  | { state: 'idle' }
  | { state: 'recording'; workOrderId: string; startedAt: number; seconds: number }
  | { state: 'saved'; note: FixNote }

export type SessionStatus = 'idle' | 'connecting' | 'live' | 'error'

interface SessionData {
  status: SessionStatus
  simulated: boolean
  vadMode: VadMode
  model: string
  sessionId: string
  orb: OrbState
  muted: boolean
  cameraOn: boolean
  turns: Turn[]
  tools: ToolRun[]
  sources: Source[]
  /** End-of-turn signal to first audio, timed by the gateway (or scripted, when simulated). */
  ttfa: number[]
  /** End of speech to first audio arriving, timed on this device. Includes the end-of-turn wait. */
  responseGap: number[]
  bargeLocal: number[]
  bargeServer: number[]
  /** Where the local barge-in figures came from: this device's own timing, or a simulator script. */
  bargeLocalSource: 'measured' | 'scripted' | null
  /** Real microphone and playback running, off by choice, or refused by the browser. */
  audio: 'off' | 'on' | 'unavailable'
  /** Speech onsets the VAD withdrew as too short. */
  vadMisfires: number
  /** Of those, the ones that paused agent playback before it resumed. */
  falseTriggers: number
  action: ActionState | null
  loto: Record<string, LotoState>
  asset: { assetId: string; name: string; faultCode?: string } | null
  cameraRead: { assetId: string; faultCode?: string } | null
  debrief: DebriefState
  error: string | null
}

interface SessionStore extends SessionData {
  /** Fix notes survive the end of a session so the Approvals page can list them. */
  fixNotes: FixNote[]
  apply(ev: ServerEvent): void
  set(patch: Partial<SessionData>): void
  resetSession(): void
  approveNote(id: string): void
}

const initial: SessionData = {
  status: 'idle',
  simulated: true,
  vadMode: 'B',
  model: '',
  sessionId: '',
  orb: 'idle',
  muted: false,
  cameraOn: false,
  turns: [],
  tools: [],
  sources: [],
  ttfa: [],
  responseGap: [],
  bargeLocal: [],
  bargeServer: [],
  bargeLocalSource: null,
  audio: 'off',
  vadMisfires: 0,
  falseTriggers: 0,
  action: null,
  loto: {},
  asset: null,
  cameraRead: null,
  debrief: { state: 'idle' },
  error: null,
}

function upsertTurn(turns: Turn[], next: Turn): Turn[] {
  const i = turns.findIndex((t) => t.id === next.id && t.role === next.role)
  if (i === -1) return [...turns, next]
  const copy = turns.slice()
  copy[i] = { ...copy[i], ...next }
  return copy
}

export const useSession = create<SessionStore>((set, get) => ({
  ...initial,
  fixNotes: [],

  set: (patch) => set(patch),

  resetSession: () => set({ ...initial }),

  approveNote: (id) =>
    set({ fixNotes: get().fixNotes.map((n) => (n.id === id ? { ...n, status: 'approved' } : n)) }),

  apply: (ev) => {
    const s = get()
    switch (ev.type) {
      case 'session':
        set({
          status: 'live',
          sessionId: ev.sessionId,
          vadMode: ev.vadMode,
          model: ev.model,
          simulated: ev.simulated,
          error: null,
        })
        break

      case 'user_speech':
        // A late "end" must not pull the orb back once the answer has started.
        if (ev.state === 'start') set({ orb: 'listening' })
        else if (s.orb === 'listening') set({ orb: 'thinking' })
        break

      case 'transcript_in':
        set({
          turns: upsertTurn(s.turns, { id: ev.turnId, role: 'user', text: ev.text, final: ev.final, lang: ev.lang }),
          // The final transcript can arrive after the answer has begun; do not undo "speaking".
          orb: ev.final ? (s.orb === 'speaking' ? 'speaking' : 'thinking') : 'listening',
        })
        break

      case 'transcript_out':
        set({
          turns: upsertTurn(s.turns, { id: ev.turnId, role: 'agent', text: ev.text, final: ev.final, lang: ev.lang }),
        })
        break

      case 'agent_audio':
        // The end of audio alone does not change the orb: turn_complete or interrupted does.
        if (ev.state === 'start') set({ orb: 'speaking' })
        break

      case 'tool_call':
        set({
          tools: [...s.tools, { callId: ev.callId, name: ev.name, args: ev.args, status: 'running' }],
          orb: s.orb === 'speaking' ? 'speaking' : 'thinking',
        })
        break

      case 'tool_result':
        set({
          tools: s.tools.map((t) =>
            t.callId === ev.callId
              ? { ...t, status: ev.ok ? 'ok' : 'error', durationMs: ev.durationMs, summary: ev.summary }
              : t,
          ),
        })
        break

      case 'sources':
        set({ sources: ev.sources })
        break

      case 'latency':
        set({ ttfa: [...s.ttfa, ev.ttfaMs] })
        break

      case 'interrupted':
        set({
          orb: 'interrupted',
          turns: s.turns.map((t) =>
            t.id === ev.turnId && t.role === 'agent' ? { ...t, interrupted: true, final: true } : t,
          ),
          bargeLocal: ev.localMs === undefined ? s.bargeLocal : [...s.bargeLocal, ev.localMs],
          // A local figure inside an event was not timed on this device.
          bargeLocalSource: ev.localMs === undefined ? s.bargeLocalSource : 'scripted',
          bargeServer: ev.serverMs === undefined ? s.bargeServer : [...s.bargeServer, ev.serverMs],
        })
        break

      case 'turn_complete':
        set({ orb: 'idle' })
        break

      case 'action_proposed':
        set({
          action: {
            phase: 'pending',
            pendingId: ev.pendingId,
            readback: ev.readback,
            items: ev.items,
            expiresAt: Date.now() + ev.expiresInS * 1000,
            totalS: ev.expiresInS,
          },
        })
        break

      case 'action_executed': {
        const items = s.action && s.action.phase !== 'cancelled' ? s.action.items : []
        set({
          action: {
            phase: 'executed',
            pendingId: ev.pendingId,
            items,
            cmmsId: ev.cmmsId,
            cmmsUrl: ev.cmmsUrl,
            summary: ev.summary,
          },
        })
        break
      }

      case 'action_cancelled':
        // A superseded proposal is replaced by the next action_proposed, so the card stays up.
        if (ev.reason !== 'superseded') {
          set({ action: { phase: 'cancelled', pendingId: ev.pendingId, reason: ev.reason } })
        }
        break

      case 'loto':
        set({
          loto: {
            ...s.loto,
            [ev.assetId]: {
              status: ev.status,
              confirmedAt: ev.status === 'confirmed' ? (ev.confirmedAt ?? Date.now()) : undefined,
            },
          },
        })
        break

      case 'asset':
        set({ asset: { assetId: ev.assetId, name: ev.name, faultCode: ev.faultCode } })
        break

      case 'camera_read':
        set({ cameraRead: { assetId: ev.assetId, faultCode: ev.faultCode } })
        break

      case 'debrief':
        if (ev.state === 'started') {
          set({
            debrief: { state: 'recording', workOrderId: ev.workOrderId, startedAt: Date.now(), seconds: ev.seconds },
          })
        } else {
          set({
            debrief: { state: 'saved', note: ev.note },
            fixNotes: [ev.note, ...s.fixNotes.filter((n) => n.id !== ev.note.id)],
          })
        }
        break

      case 'error':
        set({ error: ev.message, status: 'error', orb: 'idle' })
        break
    }
  },
}))

export function median(values: number[]): number | null {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 ? sorted[mid] : Math.round((sorted[mid - 1] + sorted[mid]) / 2)
}
