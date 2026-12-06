import { useEffect, useRef } from 'react'
import { LANG_BADGE, type Lang } from '../protocol'
import { useSession, type Turn } from '../session/store'
import { Icon } from './Icon'

export function LangBadge({ lang }: { lang?: Lang }) {
  if (!lang) return null
  const b = LANG_BADGE[lang]
  return (
    <span className="lang-badge" title={b.name} aria-label={b.name}>
      {b.short}
    </span>
  )
}

/** Large captions on the technician's screen: the last thing each side said. */
export function CaptionStrip() {
  const turns = useSession((s) => s.turns)
  const tail = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Follow the answer as it grows, so the newest words stay above the controls.
    tail.current?.scrollIntoView({ block: 'end' })
  }, [turns])
  const lastUser = [...turns].reverse().find((t) => t.role === 'user')
  const lastAgent = [...turns].reverse().find((t) => t.role === 'agent')
  // Only show the agent line if it answers the latest user line.
  const agentIsCurrent = lastAgent && (!lastUser || turns.indexOf(lastAgent) > turns.indexOf(lastUser))

  if (!lastUser && !lastAgent) return null

  return (
    <div className="captions" aria-live="polite">
      {lastUser && (
        <p className="caption caption--user" lang={lastUser.lang}>
          <LangBadge lang={lastUser.lang} />
          <span>{lastUser.text}</span>
        </p>
      )}
      {agentIsCurrent && lastAgent && (
        <p className="caption caption--agent" lang={lastAgent.lang} data-interrupted={lastAgent.interrupted || undefined}>
          <span>{lastAgent.text}</span>
          {lastAgent.interrupted && (
            <span className="caption__cut">
              <Icon name="front_hand" size={16} filled /> interrupted
            </span>
          )}
        </p>
      )}
      <div ref={tail} />
    </div>
  )
}

function Row({ turn }: { turn: Turn }) {
  return (
    <li className="tr-row" data-role={turn.role} data-partial={!turn.final || undefined}>
      <div className="tr-row__meta">
        <Icon name={turn.role === 'user' ? 'person' : 'engineering'} size={18} />
        <span className="t-label">{turn.role === 'user' ? 'Technician' : 'PoochLo'}</span>
        <LangBadge lang={turn.lang} />
        {turn.interrupted && (
          <span className="tr-row__cut">
            <Icon name="front_hand" size={14} filled /> interrupted
          </span>
        )}
      </div>
      <p className="tr-row__text" lang={turn.lang}>
        {turn.text}
      </p>
    </li>
  )
}

/** Full running transcript for the glass box, with a language badge per turn. */
export function Transcript() {
  const turns = useSession((s) => s.turns)
  const listRef = useRef<HTMLOListElement>(null)

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [turns])

  if (turns.length === 0) {
    return <p className="empty-note">The conversation appears here, with the detected language of each turn.</p>
  }

  return (
    <ol className="transcript" ref={listRef}>
      {turns.map((t) => (
        <Row turn={t} key={`${t.role}-${t.id}`} />
      ))}
    </ol>
  )
}
