import { M3eButton } from '@m3e/react/button'
import { useEffect, useState } from 'react'
import { t } from '../i18n'
import type { ActionKind, Lang } from '../protocol'
import { cancelAction, confirmAction } from '../session/controller'
import { useSession } from '../session/store'
import type { IconName } from '../theme/icons'
import { Icon } from './Icon'

const KIND_ICON: Record<ActionKind, IconName> = {
  create_work_order: 'assignment_add',
  reserve_part: 'inventory_2',
  log_fault: 'error',
  close_work_order: 'task_alt',
  escalate: 'forum',
}

function useSecondsLeft(expiresAt: number | null) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (expiresAt === null) return
    const id = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(id)
  }, [expiresAt])
  return expiresAt === null ? 0 : Math.max(0, Math.ceil((expiresAt - now) / 1000))
}

/**
 * The two-phase write, made visible. Nothing reaches the CMMS until the
 * technician confirms, by voice or with the button. A pending action expires
 * after three minutes.
 */
export function ActionCard({ lang }: { lang: Lang | 'auto' | undefined }) {
  const action = useSession((s) => s.action)
  const simulated = useSession((s) => s.simulated)
  const left = useSecondsLeft(action?.phase === 'pending' ? action.expiresAt : null)

  if (!action || action.phase === 'cancelled') return null

  if (action.phase === 'executed') {
    return (
      <section className="action action--done" aria-label="Action completed">
        <div className="action__head">
          <Icon name="check_circle" size={28} filled className="action__ok" />
          <div>
            <p className="t-title">{t('done', lang)}</p>
            <p className="t-body-s">{action.summary}</p>
          </div>
        </div>
        <ul className="action__items">
          {action.items.map((it) => (
            <li key={it.label}>
              <Icon name={KIND_ICON[it.kind]} size={20} />
              <span className="t-label">{it.label}</span>
              <span>{it.detail}</span>
            </li>
          ))}
        </ul>
        <div className="action__foot">
          <span className="action__id t-num">{action.cmmsId}</span>
          {action.cmmsUrl ? (
            <a className="action__link" href={action.cmmsUrl} target="_blank" rel="noreferrer">
              Open in Atlas <Icon name="open_in_new" size={18} />
            </a>
          ) : (
            simulated && <span className="pl-sim-tag">SIMULATED · no CMMS record</span>
          )}
        </div>
      </section>
    )
  }

  const pct = (left / action.totalS) * 100
  const mm = Math.floor(left / 60)
  const ss = String(left % 60).padStart(2, '0')

  return (
    <section className="action" aria-label="Action waiting for your confirmation">
      <div className="action__head">
        <div className="action__ring" style={{ ['--pct' as string]: `${pct}%` }} aria-label={`Expires in ${mm}:${ss}`}>
          <span className="t-num">
            {mm}:{ss}
          </span>
        </div>
        <div>
          <p className="action__hint">{t('sayYes', lang)}</p>
          <p className="action__readback">{action.readback}</p>
        </div>
      </div>
      <ul className="action__items">
        {action.items.map((it) => (
          <li key={it.label}>
            <Icon name={KIND_ICON[it.kind]} size={20} />
            <span className="t-label">{it.label}</span>
            <span>{it.detail}</span>
          </li>
        ))}
      </ul>
      <div className="action__buttons">
        <M3eButton variant="outlined" className="glove-btn" onClick={cancelAction}>
          <Icon slot="icon" name="close" />
          {t('cancel', lang)}
        </M3eButton>
        <M3eButton variant="filled" className="glove-btn pl-brand-btn" onClick={confirmAction}>
          <Icon slot="icon" name="check" />
          {t('confirm', lang)}
        </M3eButton>
      </div>
    </section>
  )
}
