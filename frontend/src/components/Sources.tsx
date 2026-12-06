import { M3eAssistChip } from '@m3e/react/chips'
import { useEffect, useRef, useState } from 'react'
import type { DocType, Source } from '../protocol'
import { useSession } from '../session/store'
import type { IconName } from '../theme/icons'
import { Icon } from './Icon'

const DOC_ICON: Record<DocType, IconName> = {
  manual: 'menu_book',
  sop: 'verified_user',
  chat: 'chat',
  fix_note: 'build',
}

const DOC_LABEL: Record<DocType, string> = {
  manual: 'Manual',
  sop: 'SOP',
  chat: 'WhatsApp',
  fix_note: 'Fix note',
}

/** "2026-11-14" -> "14 Nov 2026". Anything else is shown as it came. */
function shortDate(date: string | undefined) {
  if (!date) return ''
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date)
  if (!m) return date
  const month = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(m[2]) - 1]
  return `${Number(m[3])} ${month} ${m[1]}`
}

function chipText(s: Source) {
  if (s.docType === 'chat') return `${s.sender ?? 'Chat'} · ${shortDate(s.date)}`.trim()
  const section = s.section?.split(' ')[0]
  return section ? `${s.doc} §${section}` : s.doc
}

/** Citation chips. Tapping one opens the snippet the answer was grounded on. */
export function SourceChips({ compact = false }: { compact?: boolean }) {
  const sources = useSession((s) => s.sources)
  const [open, setOpen] = useState<Source | null>(null)

  if (sources.length === 0) {
    return compact ? null : <p className="empty-note">Citations appear here when an answer is grounded in a document.</p>
  }

  return (
    <>
      <div className="chips" role="list" aria-label="Sources for this answer">
        {sources.map((s) => (
          <span role="listitem" key={s.id}>
            <M3eAssistChip onClick={() => setOpen(s)}>
              <Icon slot="icon" name={DOC_ICON[s.docType]} size={18} />
              {chipText(s)}
              {!s.approved && <span className="chip-flag">unverified</span>}
            </M3eAssistChip>
          </span>
        ))}
      </div>
      <SourceSheet source={open} onClose={() => setOpen(null)} />
    </>
  )
}

function SourceSheet({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (source && !d.open) d.showModal()
    if (!source && d.open) d.close()
  }, [source])

  return (
    <dialog
      ref={ref}
      className="sheet"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
    >
      {source && (
        <div className="sheet__body">
          <header className="sheet__head">
            <span className="sheet__badge">
              <Icon name={DOC_ICON[source.docType]} size={20} />
              {DOC_LABEL[source.docType]}
            </span>
            <button className="icon-btn" onClick={onClose} aria-label="Close">
              <Icon name="close" />
            </button>
          </header>
          <h2 className="t-title">{source.doc}</h2>
          <p className="t-body-s t-muted">
            {[source.section, source.sender, shortDate(source.date)].filter(Boolean).join(' · ')}
          </p>
          <blockquote className="sheet__quote">{source.snippet}</blockquote>
          <div className="sheet__meta">
            {source.hazard !== 'none' && (
              <span className="hazard-tag">
                <Icon name="warning" size={16} filled />
                Hazard: {source.hazard}
              </span>
            )}
            {!source.approved && <span className="chip-flag">Unverified: awaiting supervisor approval</span>}
            {source.score !== undefined && (
              <span className="t-body-s t-muted t-num">Match {source.score.toFixed(2)}</span>
            )}
          </div>
        </div>
      )}
    </dialog>
  )
}
