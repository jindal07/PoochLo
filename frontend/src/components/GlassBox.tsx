import type { ReactNode } from 'react'
import { isSimulatedMode } from '../session/controller'
import { useSettings } from '../session/settings'
import { useSession } from '../session/store'
import type { IconName } from '../theme/icons'
import { Icon } from './Icon'
import { LatencyMeter } from './LatencyMeter'
import { LotoChips } from './Loto'
import { NoiseMeter } from './NoiseMeter'
import { SourceChips } from './Sources'
import { ToolTimeline } from './ToolTimeline'
import { Transcript } from './Transcript'

function Section({ icon, title, children, grow }: { icon: IconName; title: string; children: ReactNode; grow?: boolean }) {
  return (
    <section className="gb-section" data-grow={grow || undefined}>
      <h3 className="gb-section__title">
        <Icon name={icon} size={18} />
        {title}
      </h3>
      {children}
    </section>
  )
}

/**
 * The glass box: what the agent heard, what it looked up, what it is about to
 * do and how fast it responded. A side pane on wide screens, a bottom sheet on
 * a phone.
 */
export function GlassBox() {
  const sessionSimulated = useSession((s) => s.simulated)
  const vadMode = useSession((s) => s.vadMode)
  const status = useSession((s) => s.status)
  // Before a session starts there is no session to ask, so the label follows whether a gateway is connected.
  useSettings((s) => s.gatewayUrl + String(s.sameOriginGateway))
  const simulated = status === 'live' ? sessionSimulated : isSimulatedMode()
  const action = useSession((s) => s.action)

  return (
    <div className="gb">
      <header className="gb__head">
        <h2 className="t-title">Glass box</h2>
        <span className="gb__meta">
          {status === 'live' && <span className="meta-pill">VAD {vadMode === 'A' ? 'A · server' : 'B · client'}</span>}
          {simulated && <span className="pl-sim-tag">SIMULATED</span>}
        </span>
      </header>

      <div className="gb__cols">
        <div className="gb__col">
          <Section icon="speed" title="Latency">
            <LatencyMeter />
            <NoiseMeter />
          </Section>
          <Section icon="forum" title="Transcript" grow>
            <Transcript />
          </Section>
        </div>
        <div className="gb__col">
          <Section icon="handyman" title="Tool calls">
            <ToolTimeline />
          </Section>
          <Section icon="menu_book" title="Sources">
            <SourceChips />
          </Section>
          <Section icon="assignment_add" title="Action">
            {action?.phase === 'pending' && (
              <div className="gb-action">
                <div className="gb-action__row">
                  <span className="status-pill" data-kind="pending">
                    <Icon name="hourglass_top" size={16} /> Awaiting confirmation
                  </span>
                  <span className="t-mono t-muted">{action.pendingId}</span>
                </div>
                <p className="gb-action__readback">{action.readback}</p>
                <p className="empty-note">Nothing has been written to the CMMS yet.</p>
              </div>
            )}
            {action?.phase === 'executed' && (
              <div className="gb-action">
                <div className="gb-action__row">
                  <span className="status-pill" data-kind="ok">
                    <Icon name="check_circle" size={16} filled /> Executed
                  </span>
                  <b className="t-num">{action.cmmsId}</b>
                  {simulated && <span className="pl-sim-tag">SIMULATED</span>}
                </div>
                <p className="t-body-s">{action.summary}</p>
              </div>
            )}
            {(!action || action.phase === 'cancelled') && (
              <p className="empty-note">
                {action?.phase === 'cancelled'
                  ? 'The last proposed action was cancelled. Nothing was written to the CMMS.'
                  : 'A proposed write shows here with its read-back before anything reaches the CMMS.'}
              </p>
            )}
          </Section>
          <Section icon="lock" title="Lockout-tagout">
            <LotoChips />
          </Section>
        </div>
      </div>
    </div>
  )
}
