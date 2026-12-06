// The event contract between the browser and the live gateway (spec §8.2).
// backend/app/protocol.py mirrors this file. The simulated transport emits the
// same events, which is what lets the UI be built before the backend exists.
//
// Additions to the spec's event list, recorded in PROGRESS.md: session,
// user_speech, agent_audio, action_cancelled, loto, asset, camera_read, debrief, error.

export type Lang = 'hi' | 'hinglish' | 'ta' | 'mr' | 'en'
export type VadMode = 'A' | 'B'
export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'interrupted'

export type DocType = 'manual' | 'sop' | 'chat' | 'fix_note'
export type Hazard = 'none' | 'electrical' | 'pressure'

export interface Source {
  id: string
  docType: DocType
  doc: string
  section?: string
  date?: string
  sender?: string
  snippet: string
  hazard: Hazard
  /** Fix notes are retrievable before a supervisor approves them, but must be labelled. */
  approved: boolean
  score?: number
}

export type ActionKind = 'create_work_order' | 'reserve_part' | 'log_fault' | 'close_work_order' | 'escalate'

export interface ActionItem {
  kind: ActionKind
  label: string
  detail: string
}

export interface FixNote {
  id: string
  workOrderId: string
  assetId: string
  faultCode?: string
  cause: string
  action: string
  parts: string[]
  minutes: number
  tip: string
  language: Lang
  status: 'pending_approval' | 'approved'
  author: string
  simulated: boolean
}

export type ServerEvent =
  | { type: 'session'; sessionId: string; vadMode: VadMode; model: string; simulated: boolean }
  /** The model side has opened or closed the technician's turn (server VAD in mode A, the echo of our own signals in mode B). */
  | { type: 'user_speech'; state: 'start' | 'end' }
  | { type: 'transcript_in'; turnId: string; text: string; final: boolean; lang?: Lang }
  | { type: 'transcript_out'; turnId: string; text: string; final: boolean; lang?: Lang }
  /** Marks the first and last audio frame of an agent turn. The PCM itself travels as binary frames. */
  | { type: 'agent_audio'; turnId: string; state: 'start' | 'end' }
  | { type: 'tool_call'; callId: string; name: string; args: Record<string, unknown> }
  | { type: 'tool_result'; callId: string; name: string; ok: boolean; durationMs: number; summary?: string }
  | { type: 'sources'; turnId: string; sources: Source[] }
  | { type: 'interrupted'; turnId: string; localMs?: number; serverMs?: number }
  | { type: 'turn_complete'; turnId: string }
  /**
   * ttfaMs: end-of-turn signal to first agent audio, on the gateway's clock (spec §8.2).
   * endpointMs: the silence the server waits before it signals end of turn (mode A), which ttfaMs leaves out.
   */
  | { type: 'latency'; turnId: string; ttfaMs: number; endpointMs?: number }
  | {
      type: 'action_proposed'
      pendingId: string
      readback: string
      items: ActionItem[]
      expiresInS: number
    }
  | { type: 'action_executed'; pendingId: string; cmmsId: string; cmmsUrl?: string; summary: string }
  | { type: 'action_cancelled'; pendingId: string; reason: 'user' | 'expired' | 'superseded' }
  | { type: 'loto'; assetId: string; status: 'required' | 'confirmed'; confirmedAt?: number }
  | { type: 'asset'; assetId: string; name: string; faultCode?: string }
  | { type: 'camera_read'; assetId: string; faultCode?: string }
  | { type: 'debrief'; state: 'started'; workOrderId: string; seconds: number }
  | { type: 'debrief'; state: 'saved'; note: FixNote }
  | { type: 'error'; message: string }

export type ClientEvent =
  | { type: 'image'; data: string }
  | { type: 'activity_start' }
  | { type: 'activity_end' }
  /** A timing taken on this device, for the agent turn it belongs to. */
  | { type: 'metric'; name: 'barge_in_local' | 'barge_in_server' | 'response_gap'; ms: number; turnId?: string }
  | { type: 'text'; text: string }
  /** Tap-to-interrupt: stop the current answer. */
  | { type: 'interrupt' }
  /** Touch fallbacks for the spoken yes / no on a pending action. */
  | { type: 'action_confirm'; pendingId: string }
  | { type: 'action_cancel'; pendingId: string }

export const LANG_BADGE: Record<Lang, { short: string; name: string }> = {
  hi: { short: 'हिं', name: 'Hindi' },
  hinglish: { short: 'Hi+En', name: 'Hinglish' },
  ta: { short: 'த', name: 'Tamil' },
  mr: { short: 'म', name: 'Marathi' },
  en: { short: 'EN', name: 'English' },
}
