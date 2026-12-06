import { useEffect, useState } from 'react'
import { t } from '../i18n'
import type { Lang } from '../protocol'
import { useSession } from '../session/store'
import { Icon } from './Icon'

const VALID_MS = 4 * 60 * 60 * 1000

function remaining(confirmedAt: number | undefined, now: number) {
  if (!confirmedAt) return null
  const left = Math.max(0, confirmedAt + VALID_MS - now)
  const h = Math.floor(left / 3_600_000)
  const m = Math.floor((left % 3_600_000) / 60_000)
  return `${h} h ${String(m).padStart(2, '0')} m`
}

/**
 * Lockout-tagout status on the technician's screen. "Not confirmed" uses a
 * black-and-yellow hazard stripe with a lock icon and text, so it cannot be
 * mistaken for the plain brand yellow used elsewhere.
 */
export function LotoBanner({ lang }: { lang: Lang | 'auto' | undefined }) {
  const loto = useSession((s) => s.loto)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30_000)
    return () => window.clearInterval(id)
  }, [])

  const entries = Object.entries(loto)
  if (entries.length === 0) return null

  return (
    <div className="loto-stack">
      {entries.map(([assetId, st]) =>
        st.status === 'required' ? (
          <div className="loto loto--required" role="alert" key={assetId}>
            <div className="loto__inner">
              <Icon name="lock" size={28} filled />
              <div>
                <p className="loto__title">
                  {t('lotoRequired', lang)} · {assetId}
                </p>
                <p className="t-body-s">{t('lotoLocked', lang)}</p>
              </div>
            </div>
          </div>
        ) : (
          <div className="loto loto--confirmed" role="status" key={assetId}>
            <Icon name="lock_open" size={22} filled />
            <span className="loto__title">
              {t('lotoConfirmed', lang)} · {assetId}
            </span>
            <span className="t-body-s t-num loto__valid">valid {remaining(st.confirmedAt, now)}</span>
          </div>
        ),
      )}
    </div>
  )
}

/** Compact per-asset chips for the glass box. */
export function LotoChips() {
  const loto = useSession((s) => s.loto)
  const entries = Object.entries(loto)

  if (entries.length === 0) {
    return <p className="empty-note">No hazardous procedure requested in this session.</p>
  }

  return (
    <div className="chips">
      {entries.map(([assetId, st]) => (
        <span className="loto-chip" data-status={st.status} key={assetId}>
          <Icon name={st.status === 'confirmed' ? 'lock_open' : 'lock'} size={18} filled />
          {assetId} · {st.status === 'confirmed' ? 'LOTO confirmed' : 'LOTO required'}
        </span>
      ))}
    </div>
  )
}
