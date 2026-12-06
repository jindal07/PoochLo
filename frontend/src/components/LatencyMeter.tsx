import { median, useSession } from '../session/store'
import type { IconName } from '../theme/icons'
import { Icon } from './Icon'

interface TileProps {
  icon: IconName
  label: string
  hint: string
  values: number[]
  /** Target in ms from spec §8.9. At or under the target is a pass. */
  target: number
  /** Full width of the bar, in ms. */
  scale: number
  /** Provenance, shown only when it needs saying. */
  tag?: 'SIM' | 'MEASURED'
}

function Tile({ icon, label, hint, values, target, scale, tag }: TileProps) {
  const last = values.length ? values[values.length - 1] : null
  const p50 = median(values)
  const pass = last !== null && last <= target
  const pct = last === null ? 0 : Math.min(100, (last / scale) * 100)

  return (
    <div className="lat-tile" data-state={last === null ? 'empty' : pass ? 'pass' : 'miss'}>
      <div className="lat-tile__head">
        <Icon name={icon} size={18} />
        <span className="t-label">{label}</span>
      </div>
      <div className="lat-tile__value t-num">
        {last === null ? <span className="lat-tile__dash">–</span> : last}
        <span className="lat-tile__unit">ms</span>
        {last !== null && (
          <Icon
            name={pass ? 'check_circle' : 'warning'}
            size={18}
            filled
            className="lat-tile__verdict"
            label={pass ? 'Within target' : 'Over target'}
          />
        )}
      </div>
      <div
        className="lat-bar"
        role="img"
        aria-label={last === null ? `${label}: no measurement yet` : `${label}: ${last} ms, target ${target} ms`}
      >
        <div className="lat-bar__fill" style={{ width: `${pct}%` }} />
        <div className="lat-bar__target" style={{ left: `${(target / scale) * 100}%` }} />
      </div>
      <div className="lat-tile__foot t-num">
        <span>
          {hint}
          {tag && last !== null && (
            <span className="lat-tile__tag" data-kind={tag === 'MEASURED' ? 'measured' : undefined}>
              {tag}
            </span>
          )}
        </span>
        <span>
          p50 {p50 === null ? '–' : `${p50} ms`} · n={values.length}
        </span>
      </div>
    </div>
  )
}

export function LatencyMeter() {
  const ttfa = useSession((s) => s.ttfa)
  const responseGap = useSession((s) => s.responseGap)
  const bargeLocal = useSession((s) => s.bargeLocal)
  const bargeServer = useSession((s) => s.bargeServer)
  const simulated = useSession((s) => s.simulated)
  const localSource = useSession((s) => s.bargeLocalSource)
  const audio = useSession((s) => s.audio)
  const misfires = useSession((s) => s.vadMisfires)
  const falseTriggers = useSession((s) => s.falseTriggers)
  const sim = simulated ? 'SIM' : undefined

  return (
    <>
      <div className="lat-grid">
        {/* Live: timed on this device from the end of speech. Simulated: the scripted figure. */}
        <Tile
          icon="speed"
          label="First audio"
          hint="target ≤ 1000"
          values={simulated ? ttfa : responseGap}
          target={1000}
          scale={2000}
          tag={sim}
        />
        <Tile
          icon="front_hand"
          label="Barge-in, local"
          hint="target ≤ 300"
          values={bargeLocal}
          target={300}
          scale={600}
          tag={localSource === 'measured' ? (simulated ? 'MEASURED' : undefined) : sim}
        />
        <Tile icon="sensors" label="Barge-in, server" hint="target ≤ 1000" values={bargeServer} target={1000} scale={1500} tag={sim} />
      </div>
      {!simulated && (
        <p className="lat-note t-num">
          First audio counts from when you stop speaking. From the end-of-turn signal alone, the model took{' '}
          <b>{median(ttfa) === null ? '–' : `${median(ttfa)} ms`}</b> (p50, n={ttfa.length}).
        </p>
      )}
      {audio === 'on' && (
        <p className="lat-note t-num">
          Short noises ignored: <b>{misfires}</b>
          {' · '}
          paused then resumed playback: <b>{falseTriggers}</b>
        </p>
      )}
    </>
  )
}

/** One-line summary for the phone's bottom-sheet peek. */
export function LatencyPeek() {
  const simulated = useSession((s) => s.simulated)
  const ttfa = useSession((s) => (simulated ? s.ttfa : s.responseGap))
  const bargeLocal = useSession((s) => s.bargeLocal)
  const lastTtfa = ttfa.length ? ttfa[ttfa.length - 1] : null
  const lastBarge = bargeLocal.length ? bargeLocal[bargeLocal.length - 1] : null

  return (
    <span className="lat-peek t-num">
      <span className="lat-peek__item">
        <Icon name="speed" size={18} />
        First audio <b>{lastTtfa === null ? '–' : `${lastTtfa} ms`}</b>
      </span>
      <span className="lat-peek__item">
        <Icon name="front_hand" size={18} />
        Barge-in <b>{lastBarge === null ? '–' : `${lastBarge} ms`}</b>
      </span>
    </span>
  )
}
