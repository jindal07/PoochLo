import { M3eSuggestionChip } from '@m3e/react/chips'
import { useEffect, useRef, useState } from 'react'
import { ActionCard } from '../components/ActionCard'
import { CameraPreview } from '../components/CameraPreview'
import { DebriefCard } from '../components/DebriefCard'
import { GlassBox } from '../components/GlassBox'
import { Icon } from '../components/Icon'
import { LatencyPeek } from '../components/LatencyMeter'
import { LiveControls } from '../components/LiveControls'
import { LotoBanner } from '../components/Loto'
import { SourceChips } from '../components/Sources'
import { CaptionStrip, LangBadge } from '../components/Transcript'
import { VoiceOrb } from '../components/VoiceOrb'
import { useWindowClass } from '../hooks/useWindowClass'
import { t } from '../i18n'
import type { Lang, OrbState } from '../protocol'
import { isSimulatedMode, playScenario, preloadAudio, startSession } from '../session/controller'
import { useSettings } from '../session/settings'
import { SCENARIO_ORDER, SCENARIOS, type ScenarioId } from '../session/sim/scenarios'
import { useSession } from '../session/store'

const ORB_KEY: Record<OrbState, 'ready' | 'listening' | 'thinking' | 'speaking' | 'interrupted'> = {
  idle: 'ready',
  listening: 'listening',
  thinking: 'thinking',
  speaking: 'speaking',
  interrupted: 'interrupted',
}

function SimBanner() {
  const audio = useSession((s) => s.audio)
  return (
    <div className="sim-banner" role="note">
      <Icon name="science" size={20} />
      <span>
        <b>SIMULATED</b> scripted conversation.
        <span className="sim-banner__more">
          {audio === 'on'
            ? ' The agent voice is a synthetic sound. Only the local barge-in time is measured, on this device; every other number is a placeholder.'
            : audio === 'unavailable'
              ? ' Microphone unavailable, so this is a silent walk-through. Every number is a placeholder, not a measurement.'
              : ' No audio is sent and every number is a placeholder, not a measurement.'}
        </span>
      </span>
    </div>
  )
}

/** Which scripted conversation the Start button plays: ?scenario=bargetest */
function startScenario(): ScenarioId {
  const id = new URLSearchParams(window.location.search).get('scenario')
  return id && id in SCENARIOS ? (id as ScenarioId) : 'e47'
}

function StatusChip() {
  const status = useSession((s) => s.status)
  const simulated = useSession((s) => s.simulated)
  if (status === 'live') {
    return (
      <span className="status-pill" data-kind={simulated ? 'sim' : 'live'}>
        <span className="status-pill__dot" />
        {simulated ? 'Simulated' : 'Live'}
      </span>
    )
  }
  if (status === 'connecting') return <span className="status-pill">Connecting…</span>
  if (status === 'error') {
    return (
      <span className="status-pill" data-kind="error">
        <Icon name="cloud_off" size={16} /> Offline
      </span>
    )
  }
  return null
}

/** Auto-start switch for design review and screenshots: ?autostart=e47 */
function useAutostart() {
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('autostart')
    if (id && id in SCENARIOS && isSimulatedMode()) void startSession(id as ScenarioId)
  }, [])
}

export function LivePage() {
  useAutostart()
  useEffect(() => {
    void preloadAudio()
  }, [])
  const wc = useWindowClass()
  const status = useSession((s) => s.status)
  const orb = useSession((s) => s.orb)
  const asset = useSession((s) => s.asset)
  const error = useSession((s) => s.error)
  const turns = useSession((s) => s.turns)
  const langHint = useSettings((s) => s.langHint)
  // Subscribed so the page re-renders when a gateway is configured or found at this origin.
  useSettings((s) => s.gatewayUrl + String(s.sameOriginGateway))
  const [sheetOpen, setSheetOpen] = useState(false)

  const live = status === 'live'
  const simMode = isSimulatedMode()
  // Technician-facing labels follow the language they last spoke, else the hint from Settings.
  const spoken: Lang | undefined = [...turns].reverse().find((x) => x.role === 'user')?.lang
  const lang: Lang | 'auto' = spoken ?? langHint
  const compact = wc === 'compact'
  const action = useSession((s) => s.action)
  const debriefState = useSession((s) => s.debrief.state)
  const debriefing = debriefState !== 'idle'
  const hasAction = action !== null && action.phase !== 'cancelled'
  const hasCard = hasAction || debriefing
  // The orb is the hero until there is something to read; then it makes room.
  const orbSize = !live
    ? compact ? 216 : 248
    : hasCard
      ? compact ? 64 : 80
      : turns.length > 0
        ? compact ? 128 : 168
        : compact ? 176 : 224
  const flowEnd = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Keep the debrief card in view as it changes from countdown to fix note.
    if (debriefing) flowEnd.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [debriefing, debriefState])

  return (
    <div className="live" data-live={live || undefined}>
      <section className="stage" aria-label="Conversation">
        <header className="stage__top">
          <div className="stage__brand">
            <span className="wordmark">PoochLo</span>
          </div>
          <div className="stage__ctx">
            {asset && (
              <span className="asset-chip">
                <Icon name="precision_manufacturing" size={18} />
                <b>{asset.assetId}</b>
                <span className="asset-chip__name">{asset.name}</span>
                {asset.faultCode && <span className="asset-chip__fault">{asset.faultCode}</span>}
              </span>
            )}
            <LangBadge lang={spoken} />
            <StatusChip />
          </div>
        </header>

        {simMode && live && <SimBanner />}
        {live && <LotoBanner lang={lang} />}

        {live && (
          <div className="stage__orb" data-row={hasCard || undefined}>
            <CameraPreview />
            <VoiceOrb state={orb} label={t(ORB_KEY[orb], lang)} size={orbSize} />
            <p className="orb-label" data-state={orb}>
              {t(ORB_KEY[orb], lang)}
            </p>
          </div>
        )}

        <div className="stage__scroll">
          {!live && (
            <div className="stage__orb">
              <button
                className="orb-btn"
                onClick={() => void startSession(simMode ? startScenario() : undefined)}
                disabled={status === 'connecting'}
                aria-label={t('tapToStart', lang)}
              >
                <VoiceOrb state="idle" label="" size={orbSize} />
              </button>
              <p className="orb-label" data-state="idle">
                {status === 'connecting' ? 'Connecting…' : t('tapToStart', lang)}
              </p>
            </div>
          )}

          {!live && (
            <div className="hero">
              <h1 className="t-display">
                Kuch bhi doubt ho, <span className="hero__mark">bas pooch lo.</span>
              </h1>
              <p className="hero__sub t-muted">
                Ask about a fault in Hindi, Tamil or Marathi. Hands-free, grounded in the manual and the shift log.
              </p>
              {error && (
                <p className="hero__error" role="alert">
                  <Icon name="error" size={20} filled /> {error}
                </p>
              )}
              <button
                className="start-btn"
                onClick={() => void startSession(simMode ? startScenario() : undefined)}
                disabled={status === 'connecting'}
              >
                <Icon name="mic" size={32} filled />
                <span>{simMode ? 'Start demo conversation' : 'Start'}</span>
              </button>
              {simMode && (
                <p className="hero__note">
                  <span className="pl-sim-tag">SIMULATED</span>
                  <span className="t-body-s t-muted">No gateway connected yet, so this plays a scripted conversation.</span>
                </p>
              )}
            </div>
          )}

          {live && (
            <div className="stage__flow">
              <CaptionStrip />
              <SourceChips compact />
              <DebriefCard />
              {simMode && orb === 'idle' && (
                <div className="prompts" aria-label="Simulated scenarios">
                  <span className="t-label">Play a scenario</span>
                  <div className="chips">
                    {SCENARIO_ORDER.map((id) => (
                      <M3eSuggestionChip key={id} onClick={() => playScenario(id)}>
                        <Icon slot="icon" name="play_arrow" size={18} />
                        {SCENARIOS[id].label}
                      </M3eSuggestionChip>
                    ))}
                  </div>
                </div>
              )}
              <div ref={flowEnd} />
            </div>
          )}
        </div>

        {live && (
          <div className="stage__dock">
            <ActionCard lang={lang} />
          </div>
        )}

        {live && <LiveControls lang={lang} />}

        {live && compact && (
          <button className="peek" onClick={() => setSheetOpen(true)} aria-label="Open the glass box">
            <span className="peek__handle" />
            <LatencyPeek />
            <Icon name="expand_less" />
          </button>
        )}
      </section>

      {compact ? (
        <div className="gb-sheet" data-open={sheetOpen || undefined} aria-hidden={!sheetOpen}>
          <div className="gb-sheet__scrim" onClick={() => setSheetOpen(false)} />
          <div className="gb-sheet__panel" role="dialog" aria-label="Glass box">
            <button className="gb-sheet__close" onClick={() => setSheetOpen(false)} aria-label="Close the glass box">
              <span className="peek__handle" />
              <Icon name="expand_more" />
            </button>
            <GlassBox />
          </div>
        </div>
      ) : (
        <aside className="pane" aria-label="Glass box">
          <GlassBox />
        </aside>
      )}
    </div>
  )
}
