import { M3eButton } from '@m3e/react/button'
import { useEffect, useRef, useState } from 'react'
import { Icon } from '../components/Icon'
import { LiveControls } from '../components/LiveControls'
import { SourceChips } from '../components/Sources'
import { CaptionStrip } from '../components/Transcript'
import { VoiceOrb } from '../components/VoiceOrb'
import type { Lang } from '../protocol'
import { endSession, gatewayBase, isSimulatedMode, startSession } from '../session/controller'
import { authHeaders, useSettings } from '../session/settings'
import { useSession } from '../session/store'

// The controlled trial (spec §8.8). Each participant decides eight scripted faults: half with PoochLo,
// half with the manual and the shift log (counterbalanced by group). Every decision is sent to the
// gateway, which records it and creates a real, closed work order in Atlas. This page never learns
// which option is right, and does not tell the participant.

interface Scenario {
  id: string
  asset: string
  fault: string
  text: string
  condition: 'poochlo' | 'control'
  options: { id: string; text: string }[]
}
interface Material {
  id: string
  title: string
}
type Phase = 'participant' | 'scenario' | 'done'

const LANGS: { value: Lang; label: string }[] = [
  { value: 'hi', label: 'हिंदी' },
  { value: 'mr', label: 'मराठी' },
  { value: 'ta', label: 'தமிழ்' },
  { value: 'en', label: 'English' },
]

function useSeconds(startedAt: number | null) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (startedAt === null) return
    const id = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(id)
  }, [startedAt])
  return startedAt === null ? 0 : Math.max(0, Math.floor((now - startedAt) / 1000))
}

/** PoochLo, inside the trial: the participant may ask anything; nothing can be written by voice. */
function TrialVoice({ participant }: { participant: string }) {
  const status = useSession((s) => s.status)
  const orb = useSession((s) => s.orb)
  const error = useSession((s) => s.error)
  const live = status === 'live'

  if (!live) {
    return (
      <div className="trial-voice trial-voice--idle">
        {error && (
          <p className="hero__error" role="alert">
            <Icon name="error" size={20} filled /> {error}
          </p>
        )}
        <button
          className="start-btn"
          disabled={status === 'connecting'}
          onClick={() => void startSession(undefined, { techId: participant, origin: 'trial', readOnly: true })}
        >
          <Icon name="mic" size={28} filled />
          <span>{status === 'connecting' ? 'Connecting…' : 'Ask PoochLo'}</span>
        </button>
        <p className="t-body-s t-muted">Ask by voice, in your own language. Use a headset.</p>
      </div>
    )
  }
  return (
    <div className="trial-voice">
      <div className="trial-voice__status">
        <VoiceOrb state={orb} label={orb} size={64} />
        <span className="orb-label" data-state={orb}>
          {orb === 'idle' ? 'Ready: ask your question' : orb.charAt(0).toUpperCase() + orb.slice(1)}
        </span>
      </div>
      <CaptionStrip />
      <SourceChips compact />
      <LiveControls lang="en" />
    </div>
  )
}

export function TrialPage() {
  const simulated = isSimulatedMode()
  useSettings((s) => s.gatewayUrl + String(s.sameOriginGateway))
  const [phase, setPhase] = useState<Phase>('participant')
  const [initials, setInitials] = useState('')
  const [consent, setConsent] = useState(false)
  const [group, setGroup] = useState<'A' | 'B'>('A')
  const [language, setLanguage] = useState<Lang>('hi')
  const [scenarios, setScenarios] = useState<Scenario[]>([])
  const [materials, setMaterials] = useState<Material[]>([])
  const [index, setIndex] = useState(0)
  const [choice, setChoice] = useState<string | null>(null)
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [docsOpened, setDocsOpened] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [recorded, setRecorded] = useState(0)
  const seconds = useSeconds(startedAt)
  // What the voice session had already done when this scenario began, so only this scenario's lookups are counted.
  const base = useRef({ tools: 0, turns: 0, session: '' })

  const scenario = scenarios[index]

  const begin = async () => {
    setBusy(true)
    setError(null)
    try {
      const res = await fetch(`${gatewayBase()}/api/trial/scenarios?group=${group}`)
      if (!res.ok) throw new Error(`The gateway answered ${res.status}`)
      const body = (await res.json()) as { scenarios: Scenario[]; materials: Material[] }
      setScenarios(body.scenarios)
      setMaterials(body.materials)
      setIndex(0)
      setRecorded(0)
      setPhase('scenario')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the scenarios')
    } finally {
      setBusy(false)
    }
  }

  const startScenario = () => {
    const s = useSession.getState()
    base.current = { tools: s.tools.length, turns: s.turns.filter((t) => t.role === 'user').length, session: s.sessionId }
    setDocsOpened(0)
    setChoice(null)
    setStartedAt(Date.now())
  }

  const submit = async () => {
    if (!scenario || choice === null || startedAt === null) return
    setBusy(true)
    setError(null)
    const s = useSession.getState()
    const voice = scenario.condition === 'poochlo'
    // Starting a voice session clears the conversation, so a session begun during this scenario counts from zero.
    const from = s.sessionId === base.current.session ? base.current : { tools: 0, turns: 0 }
    try {
      const res = await fetch(`${gatewayBase()}/api/trial/attempts`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          participant: initials.trim(),
          consent,
          group,
          scenario_id: scenario.id,
          option_id: choice,
          language,
          time_to_decision_s: (Date.now() - startedAt) / 1000,
          lookups: voice ? Math.max(0, s.tools.length - from.tools) : docsOpened,
          turns: voice ? Math.max(0, s.turns.filter((t) => t.role === 'user').length - from.turns) : 0,
        }),
      })
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? `The gateway answered ${res.status}`)
      setRecorded((n) => n + 1)
      setStartedAt(null)
      setChoice(null)
      const next = scenarios[index + 1]
      // Leaving the PoochLo half: hang up, so the control scenarios cannot be asked aloud.
      if (!next || next.condition !== 'poochlo') endSession()
      if (next) setIndex(index + 1)
      else setPhase('done')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The attempt could not be recorded')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page page--narrow">
      <header className="page__head">
        <div>
          <h1 className="t-headline">Controlled trial</h1>
          <p className="t-muted">Eight scripted faults. Half are decided with PoochLo, half with the manual and the shift log.</p>
        </div>
      </header>

      {simulated && (
        <div className="notice" role="note">
          <Icon name="cloud_off" size={22} />
          <p>
            <b>The trial needs the live system.</b> No gateway is connected, so nothing can be recorded. Open this page from
            the gateway, or set its address in Settings.
          </p>
        </div>
      )}
      {error && (
        <div className="notice" role="alert">
          <Icon name="error" size={22} />
          <p>
            <b>{error}</b>
          </p>
        </div>
      )}

      {phase === 'participant' && (
        <section className="panel">
          <h2 className="t-title">Participant</h2>
          <label className="field">
            <span className="t-label">Initials or first name only</span>
            <input value={initials} onChange={(e) => setInitials(e.target.value)} maxLength={16} autoComplete="off" placeholder="e.g. RK" />
          </label>
          <fieldset className="field">
            <legend className="t-label">Group (alternate A and B between participants)</legend>
            <div className="seg" role="radiogroup">
              {(['A', 'B'] as const).map((g) => (
                <button key={g} role="radio" aria-checked={group === g} data-on={group === g || undefined} onClick={() => setGroup(g)}>
                  Group {g}
                  <small>{g === 'A' ? 'PoochLo first' : 'Manual first'}</small>
                </button>
              ))}
            </div>
          </fieldset>
          <fieldset className="field">
            <legend className="t-label">Language they will speak to PoochLo</legend>
            <div className="seg" role="radiogroup">
              {LANGS.map((l) => (
                <button key={l.value} role="radio" aria-checked={language === l.value} data-on={language === l.value || undefined} onClick={() => setLanguage(l.value)}>
                  {l.label}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="check">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>
              The participant agrees to take part. Their initials, choices, timings and the questions they ask PoochLo are
              recorded. No audio is kept.
            </span>
          </label>
          <div className="panel__actions">
            <M3eButton
              variant="filled"
              className="pl-brand-btn glove-btn"
              disabled={simulated || busy || !consent || initials.trim() === ''}
              onClick={() => void begin()}
            >
              Begin
              <Icon slot="trailing-icon" name="arrow_forward" />
            </M3eButton>
          </div>
        </section>
      )}

      {phase === 'scenario' && scenario && (
        <section className="panel">
          <div className="trial__bar">
            <span className="t-label t-num">
              Scenario {index + 1} of {scenarios.length}
            </span>
            <span className="status-pill" data-kind={scenario.condition === 'poochlo' ? 'brand' : undefined}>
              <Icon name={scenario.condition === 'poochlo' ? 'mic' : 'menu_book'} size={16} filled />
              {scenario.condition === 'poochlo' ? 'Use PoochLo' : 'Use the manual and shift log'}
            </span>
            <span className="trial__timer t-num" aria-label="Time on this scenario">
              <Icon name="timer" size={18} />
              {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
            </span>
          </div>
          <div className="trial__steps" aria-hidden="true">
            {scenarios.map((s, i) => (
              <span key={s.id} data-state={i < index ? 'done' : i === index ? 'current' : undefined} />
            ))}
          </div>

          {startedAt === null ? (
            <>
              <p className="t-muted">
                {scenario.condition === 'poochlo'
                  ? 'For this one, find out what to do by asking PoochLo. Do not open the manual.'
                  : 'For this one, find out what to do from the manual and the shift log. PoochLo is switched off.'}
              </p>
              <div className="panel__actions">
                <M3eButton variant="filled" className="pl-brand-btn glove-btn" onClick={startScenario}>
                  <Icon slot="icon" name="play_arrow" />
                  Show the fault and start the clock
                </M3eButton>
              </div>
            </>
          ) : (
            <>
              <p className="t-label">
                {scenario.asset} · {scenario.fault}
              </p>
              <p className="trial__text">{scenario.text}</p>

              {scenario.condition === 'poochlo' ? (
                <TrialVoice participant={initials.trim()} />
              ) : (
                <div className="trial-docs">
                  <p className="t-label">Documents (each opens in a new tab)</p>
                  <div className="chips">
                    {materials.map((m) => (
                      <a key={m.id} className="doc-link" href={`${gatewayBase()}/api/docs/${m.id}`} target="_blank" rel="noreferrer" onClick={() => setDocsOpened((n) => n + 1)}>
                        <Icon name={m.id === 'whatsapp' ? 'chat' : m.id === 'loto' ? 'verified_user' : 'menu_book'} size={18} />
                        {m.title}
                      </a>
                    ))}
                  </div>
                </div>
              )}

              <p className="t-label">What would you do?</p>
              <div className="options" role="radiogroup" aria-label="Chosen fix">
                {scenario.options.map((o) => (
                  <button key={o.id} role="radio" aria-checked={choice === o.id} data-on={choice === o.id || undefined} onClick={() => setChoice(o.id)}>
                    <span className="options__dot" />
                    {o.text}
                  </button>
                ))}
              </div>
              <div className="panel__actions">
                <M3eButton variant="filled" className="pl-brand-btn glove-btn" disabled={choice === null || busy} onClick={() => void submit()}>
                  {busy ? 'Recording…' : 'This is my decision'}
                  <Icon slot="trailing-icon" name="arrow_forward" />
                </M3eButton>
              </div>
            </>
          )}
        </section>
      )}

      {phase === 'done' && (
        <section className="panel panel--center">
          <Icon name="task_alt" size={48} />
          <h2 className="t-title">All {scenarios.length} scenarios done</h2>
          <p className="t-muted">
            {recorded} decisions recorded for {initials}. Thank them: they are not told which answers were right until everyone
            has finished.
          </p>
          <div className="panel__actions">
            <M3eButton
              variant="tonal"
              onClick={() => {
                setPhase('participant')
                setInitials('')
                setConsent(false)
                setGroup(group === 'A' ? 'B' : 'A')
              }}
            >
              <Icon slot="icon" name="restart_alt" />
              Next participant
            </M3eButton>
          </div>
        </section>
      )}
    </div>
  )
}
