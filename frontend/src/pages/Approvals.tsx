import { M3eButton } from '@m3e/react/button'
import { useCallback, useEffect, useState } from 'react'
import { FixNoteFields } from '../components/DebriefCard'
import { Icon } from '../components/Icon'
import type { FixNote } from '../protocol'
import { gatewayBase, isSimulatedMode } from '../session/controller'
import { authHeaders, useSettings } from '../session/settings'
import { useSession } from '../session/store'

/**
 * Supervisor queue. A fix note is findable by the agent as soon as it is saved, but is labelled
 * unverified in answers until a supervisor approves it here. Live, the notes come from the gateway
 * (which keeps them on their work orders in Atlas); simulated, from the scripted debrief.
 */
export function ApprovalsPage() {
  const simulated = isSimulatedMode()
  useSettings((s) => s.gatewayUrl + String(s.sameOriginGateway))
  const role = useSettings((s) => s.role)
  const techId = useSettings((s) => s.techId)
  const simNotes = useSession((s) => s.fixNotes)
  const simApprove = useSession((s) => s.approveNote)
  const sessionNoteCount = simNotes.length

  const [liveNotes, setLiveNotes] = useState<FixNote[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (simulated) return
    try {
      const res = await fetch(`${gatewayBase()}/api/fix-notes`)
      if (!res.ok) throw new Error(`The gateway answered ${res.status}`)
      setLiveNotes((await res.json()) as FixNote[])
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load fix notes')
    }
  }, [simulated])

  // Reload when a debrief in this browser has just saved a note.
  useEffect(() => {
    void load()
  }, [load, sessionNoteCount])

  const approve = async (id: string) => {
    if (simulated) return simApprove(id)
    setBusy(id)
    try {
      const q = new URLSearchParams({ tech_id: techId, role })
      const res = await fetch(`${gatewayBase()}/api/fix-notes/${encodeURIComponent(id)}/approve?${q}`, { method: 'POST', headers: authHeaders() })
      if (!res.ok) throw new Error(res.status === 403 ? 'Only a supervisor can approve a fix note.' : `The gateway answered ${res.status}`)
      await load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not approve the note')
    } finally {
      setBusy(null)
    }
  }

  const notes = simulated ? simNotes : (liveNotes ?? [])
  const canApprove = simulated || role === 'supervisor'

  return (
    <div className="page page--narrow">
      <header className="page__head">
        <div>
          <h1 className="t-headline">Fix notes</h1>
          <p className="t-muted">Notes captured in debriefs. Approving one removes its “unverified” label in answers.</p>
        </div>
      </header>

      {error && (
        <div className="notice" role="alert">
          <Icon name="error" size={22} />
          <p>
            <b>{error}</b>
          </p>
        </div>
      )}

      {!simulated && !canApprove && notes.some((n) => n.status !== 'approved') && (
        <div className="notice" role="note">
          <Icon name="verified_user" size={22} />
          <p>
            <b>Supervisor only.</b> You are signed in as a technician, so you can read these notes but not approve them.
            Change the role in Settings to act as the supervisor.
          </p>
        </div>
      )}

      {notes.length === 0 ? (
        <section className="panel panel--center">
          <Icon name="fact_check" size={48} />
          <h2 className="t-title">{!simulated && liveNotes === null && !error ? 'Loading…' : 'No fix notes yet'}</h2>
          <p className="t-muted">
            {simulated
              ? 'Notes appear here after a technician finishes a debrief. In the simulated mode, play the “Debrief” scenario on the Live page.'
              : 'Notes appear here after a technician finishes a debrief by voice.'}
          </p>
        </section>
      ) : (
        <ul className="note-list">
          {notes.map((n) => (
            <li className="panel" key={n.id}>
              <header className="panel__head">
                <div>
                  <h2 className="t-title">
                    {n.assetId}
                    {n.faultCode ? ` · ${n.faultCode}` : ''}
                  </h2>
                  <p className="t-body-s t-muted">
                    {n.author} · work order {n.workOrderId}
                  </p>
                </div>
                <span className="panel__tags">
                  {n.simulated && <span className="pl-sim-tag">SIMULATED</span>}
                  <span className="status-pill" data-kind={n.status === 'approved' ? 'ok' : 'pending'}>
                    <Icon name={n.status === 'approved' ? 'check_circle' : 'pending'} size={16} filled />
                    {n.status === 'approved' ? 'Approved' : 'Pending approval'}
                  </span>
                </span>
              </header>
              <FixNoteFields note={n} />
              {n.status !== 'approved' && (
                <div className="panel__actions">
                  <M3eButton
                    variant="filled"
                    className="pl-brand-btn glove-btn"
                    disabled={!canApprove || busy === n.id}
                    onClick={() => void approve(n.id)}
                  >
                    <Icon slot="icon" name="thumb_up" />
                    Approve
                  </M3eButton>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
