import { M3eCircularProgressIndicator } from '@m3e/react/progress-indicator'
import { useEffect, useState } from 'react'
import type { FixNote } from '../protocol'
import { useSession } from '../session/store'
import { Icon } from './Icon'

export function FixNoteFields({ note }: { note: FixNote }) {
  return (
    <dl className="note">
      <div>
        <dt className="t-label">Cause</dt>
        <dd>{note.cause}</dd>
      </div>
      <div>
        <dt className="t-label">Action</dt>
        <dd>{note.action}</dd>
      </div>
      <div className="note__pair">
        <div>
          <dt className="t-label">Parts</dt>
          <dd>{note.parts.join(', ') || 'None'}</dd>
        </div>
        <div>
          <dt className="t-label">Time</dt>
          <dd className="t-num">{note.minutes} min</dd>
        </div>
      </div>
      <div className="note__tip">
        <dt className="t-label">
          <Icon name="tips_and_updates" size={16} /> Tip
        </dt>
        <dd>{note.tip}</dd>
      </div>
    </dl>
  )
}

/** The 20-second debrief: a countdown while the technician talks, then the structured fix note. */
export function DebriefCard() {
  const debrief = useSession((s) => s.debrief)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (debrief.state !== 'recording') return
    const id = window.setInterval(() => setNow(Date.now()), 200)
    return () => window.clearInterval(id)
  }, [debrief.state])

  if (debrief.state === 'idle') return null

  if (debrief.state === 'recording') {
    const elapsed = Math.min(debrief.seconds, (now - debrief.startedAt) / 1000)
    return (
      <section className="debrief" aria-label="Debrief in progress">
        <div className="debrief__ring">
          <M3eCircularProgressIndicator
            variant="wavy"
            value={elapsed}
            max={debrief.seconds}
            style={{ width: 72, height: 72 }}
            aria-label="Debrief time used"
          />
          <span className="t-num">{Math.ceil(debrief.seconds - elapsed)}s</span>
        </div>
        <div>
          <p className="t-title">Debrief</p>
          <p className="t-body-s t-muted">Cause, what you did, time taken, and one tip.</p>
        </div>
      </section>
    )
  }

  return (
    <section className="debrief debrief--saved" aria-label="Fix note saved">
      <header className="debrief__head">
        <Icon name="fact_check" size={24} />
        <p className="t-title">Fix note · {debrief.note.workOrderId}</p>
        <span className="status-pill" data-kind="pending">
          <Icon name="pending" size={16} /> Pending approval
        </span>
      </header>
      <FixNoteFields note={debrief.note} />
    </section>
  )
}
