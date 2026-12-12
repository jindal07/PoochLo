import { M3eButton } from '@m3e/react/button'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Icon } from '../components/Icon'
import { gatewayBase } from '../session/controller'
import { authHeaders } from '../session/settings'
import type { IconName } from '../theme/icons'

// The Results page on real data. Every figure comes from the gateway's summary of BigQuery and is shown
// with its n. Where nothing has been measured, the page says so; it never fills a gap with a sample.

interface Stat {
  n: number
  p50: number | null
  p90: number | null
}
interface Summary {
  generated_at: string
  work_orders_synced_at: string | null
  ftfr: { cohort: string; closed: number; judged: number; first_time_fixed: number; pending: number; rate: number | null; simulated: boolean }[]
  trial: {
    participants: number
    attempts: number
    by_condition: { condition: string; attempts: number; participants: number; correct: number; accuracy: number | null; median_time_s: number | null; median_lookups: number | null }[]
    languages: { lang: string; attempts: number }[]
    by_participant?: { participant: string; group: string; condition: string; attempts: number; correct: number; median_time_s: number | null; median_lookups: number | null }[]
    notes?: string[]
  }
  live: { turns: number; sessions: number; ttfa: Stat; response_gap: Stat; barge_local: Stat; barge_server: Stat; languages: { lang: string; turns: number }[] }
  benchmark: { runs: { run_id: string; valid_for_language_claims: boolean; trials: number }[]; has_valid_run: boolean }
  caveat: string
}

const COHORT: Record<string, string> = {
  seed_simulated: 'Seeded history',
  poochlo: 'Voice-raised work orders',
  poochlo_trial: 'Trial: with PoochLo',
  control_trial: 'Trial: control',
}
const LANG: Record<string, string> = { hi: 'Hindi', hinglish: 'Hinglish', mr: 'Marathi', ta: 'Tamil', en: 'English', unknown: 'Not detected' }
const pct = (x: number | null) => (x === null ? '–' : `${Math.round(x * 100)}%`)

function Panel({ title, sub, tag, children }: { title: string; sub: string; tag?: ReactNode; children: ReactNode }) {
  return (
    <article className="panel">
      <header className="panel__head">
        <div>
          <h2 className="t-title">{title}</h2>
          <p className="t-body-s t-muted">{sub}</p>
        </div>
        {tag}
      </header>
      {children}
    </article>
  )
}

function Empty({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <div className="empty-state">
      <Icon name={icon} size={28} />
      <p>{children}</p>
    </div>
  )
}

function RateBar({ label, rate, detail, brand, tag }: { label: string; rate: number | null; detail: string; brand?: boolean; tag?: ReactNode }) {
  return (
    <li className="rate">
      <div className="rate__head">
        <span className="rate__label">
          {label} {tag}
        </span>
        <span className="rate__value t-num">{pct(rate)}</span>
      </div>
      <div className="rate__track" role="img" aria-label={`${label}: ${pct(rate)}`}>
        <span className="rate__fill" data-brand={brand || undefined} style={{ width: `${rate === null ? 0 : rate * 100}%` }} />
      </div>
      <p className="t-body-s t-muted t-num">{detail}</p>
    </li>
  )
}

function Timing({ label, stat, target }: { label: string; stat: Stat; target?: number }) {
  const miss = target !== undefined && stat.p50 !== null && stat.p50 > target
  return (
    <tr>
      <th scope="row">{label}</th>
      <td data-miss={miss || undefined}>{stat.p50 === null ? '–' : `${stat.p50} ms`}</td>
      <td>{stat.p90 === null ? '–' : `${stat.p90} ms`}</td>
      <td>{target === undefined ? '' : `≤ ${target} ms`}</td>
      <td>n={stat.n}</td>
    </tr>
  )
}

export function ResultsPage() {
  const [data, setData] = useState<Summary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${gatewayBase()}/api/metrics/summary`)
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? `The gateway answered ${res.status}`)
      setData((await res.json()) as Summary)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the results')
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const sync = async () => {
    setBusy(true)
    try {
      const res = await fetch(`${gatewayBase()}/api/metrics/sync`, { method: 'POST', headers: authHeaders() })
      if (!res.ok) throw new Error(res.status === 401 ? 'Sync needs the access code (Settings)' : `Sync failed (${res.status})`)
      await load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sync failed')
    } finally {
      setBusy(false)
    }
  }

  const trial = data?.trial
  const withPoochlo = trial?.by_condition.find((c) => c.condition === 'poochlo')
  const control = trial?.by_condition.find((c) => c.condition === 'control')
  const maxTime = Math.max(withPoochlo?.median_time_s ?? 0, control?.median_time_s ?? 0, 1)
  const langTotal = data?.live.languages.reduce((a, l) => a + l.turns, 0) ?? 0

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1 className="t-headline">Results</h1>
          <p className="t-muted">
            {data
              ? `From BigQuery, ${new Date(data.generated_at).toLocaleString()}. Work orders synced from Atlas ${data.work_orders_synced_at ? new Date(data.work_orders_synced_at).toLocaleString() : 'never'}.`
              : 'First-time fix, the trial and response times, each with its sample size.'}
          </p>
        </div>
        <M3eButton variant="tonal" disabled={busy} onClick={() => void sync()}>
          <Icon slot="icon" name="restart_alt" />
          {busy ? 'Syncing…' : 'Sync from Atlas'}
        </M3eButton>
      </header>

      {error && (
        <div className="notice" role="alert">
          <Icon name="error" size={22} />
          <p>
            <b>{error}</b>
          </p>
        </div>
      )}

      {data && (
        <>
          <div className="panel-grid">
            <Panel title="First-time fix rate" sub="Closed corrective work orders where the same fault did not return on the same machine within 7 days">
              {data.ftfr.length === 0 ? (
                <Empty icon="monitoring">No work orders have been synced from Atlas yet.</Empty>
              ) : (
                <ul className="rates">
                  {data.ftfr.map((c) => (
                    <RateBar
                      key={c.cohort}
                      label={COHORT[c.cohort] ?? c.cohort}
                      rate={c.rate}
                      brand={c.cohort === 'poochlo_trial' || c.cohort === 'poochlo'}
                      tag={c.simulated ? <span className="pl-sim-tag">SIMULATED</span> : undefined}
                      detail={`${c.first_time_fixed} of ${c.judged} judged (n=${c.judged})${c.pending ? ` · ${c.pending} closed too recently to judge` : ''}`}
                    />
                  ))}
                </ul>
              )}
              <p className="panel__n t-body-s t-muted">
                The seeded history is designed data: its rate shows how it was built, not what any plant achieves.
              </p>
            </Panel>

            <Panel title="Trial: right fix at the first attempt" sub="Counterbalanced: each participant decides half the scenarios with PoochLo, half with the manual">
              {!trial || trial.attempts === 0 ? (
                <Empty icon="science">The trial has not been run yet. No participant has taken it, so there is nothing to compare.</Empty>
              ) : (
                <>
                  <ul className="rates">
                    {withPoochlo && <RateBar label="With PoochLo" rate={withPoochlo.accuracy} brand detail={`${withPoochlo.correct} of ${withPoochlo.attempts} attempts (n=${withPoochlo.attempts})`} />}
                    {control && <RateBar label="Control: manual and shift log" rate={control.accuracy} detail={`${control.correct} of ${control.attempts} attempts (n=${control.attempts})`} />}
                  </ul>
                  <p className="panel__n t-body-s t-muted t-num">
                    {trial.participants} participants · {trial.attempts} attempts · first answers only
                  </p>
                  {trial.by_participant && trial.by_participant.length > 0 && (
                    <table className="table t-num">
                      <thead>
                        <tr>
                          <th scope="col">Participant</th>
                          <th scope="col">With PoochLo</th>
                          <th scope="col">Control</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[...new Set(trial.by_participant.map((p) => p.participant))].map((who) => {
                          const cell = (cond: string) => {
                            const p = trial.by_participant!.find((x) => x.participant === who && x.condition === cond)
                            return p ? `${p.correct}/${p.attempts} · ${p.median_time_s === null ? '–' : Math.round(p.median_time_s) + ' s'}` : '–'
                          }
                          const g = trial.by_participant!.find((x) => x.participant === who)?.group
                          return (
                            <tr key={who}>
                              <th scope="row">{who} ({g})</th>
                              <td>{cell('poochlo')}</td>
                              <td>{cell('control')}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  )}
                  {trial.notes && trial.notes.length > 0 && (
                    <div className="notice" role="note">
                      <Icon name="info" size={20} />
                      <div>
                        <b>How the sessions ran</b>
                        <ul>
                          {trial.notes.map((n) => (
                            <li key={n}>{n}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  )}
                </>
              )}
            </Panel>

            <Panel title="Trial: time to decide" sub="Median seconds from seeing the fault to choosing a fix">
              {!trial || trial.attempts === 0 ? (
                <Empty icon="timer">No attempts recorded yet.</Empty>
              ) : (
                <ul className="rates">
                  {[withPoochlo, control].map(
                    (c) =>
                      c && (
                        <li className="rate" key={c.condition}>
                          <div className="rate__head">
                            <span className="rate__label">{c.condition === 'poochlo' ? 'With PoochLo' : 'Control'}</span>
                            <span className="rate__value t-num">{c.median_time_s === null ? '–' : `${Math.round(c.median_time_s)} s`}</span>
                          </div>
                          <div className="rate__track">
                            <span className="rate__fill" data-brand={c.condition === 'poochlo' || undefined} style={{ width: `${((c.median_time_s ?? 0) / maxTime) * 100}%` }} />
                          </div>
                          <p className="t-body-s t-muted t-num">
                            n={c.attempts} · median lookups {c.median_lookups ?? '–'}
                          </p>
                        </li>
                      ),
                  )}
                </ul>
              )}
            </Panel>

            <Panel title="Response times in live sessions" sub="Anyone using the app or the trial, including the team trying it; not technicians on a plant floor. Test scripts and the benchmark are excluded">
              {data.live.turns === 0 ? (
                <Empty icon="speed">No sessions by people have been recorded yet.</Empty>
              ) : (
                <>
                  <table className="table t-num">
                    <thead>
                      <tr>
                        <th scope="col">Measure</th>
                        <th scope="col">p50</th>
                        <th scope="col">p90</th>
                        <th scope="col">Target (p50)</th>
                        <th scope="col">Samples</th>
                      </tr>
                    </thead>
                    <tbody>
                      <Timing label="First audio after end of speech" stat={data.live.response_gap} target={1000} />
                      <Timing label="First audio after end-of-turn signal" stat={data.live.ttfa} />
                      <Timing label="Barge-in, local stop" stat={data.live.barge_local} target={300} />
                      <Timing label="Barge-in, server" stat={data.live.barge_server} target={1000} />
                    </tbody>
                  </table>
                  <p className="panel__n t-body-s t-muted t-num">
                    {data.live.turns} turns in {data.live.sessions} sessions
                  </p>
                </>
              )}
            </Panel>

            <Panel title="Languages spoken" sub="Share of technician turns in live sessions, by detected language">
              {langTotal === 0 ? (
                <Empty icon="translate">No spoken turns recorded yet.</Empty>
              ) : (
                <>
                  <ul className="mix">
                    {data.live.languages.map((l) => (
                      <li key={l.lang}>
                        <span className="mix__label">{LANG[l.lang] ?? l.lang}</span>
                        <span className="mix__track">
                          <span className="mix__fill" style={{ width: `${(l.turns / langTotal) * 100}%` }} />
                        </span>
                        <span className="mix__value t-num">{Math.round((l.turns / langTotal) * 100)}%</span>
                      </li>
                    ))}
                  </ul>
                  <p className="panel__n t-body-s t-muted t-num">n={langTotal} turns</p>
                </>
              )}
            </Panel>

            <Panel title="Noise benchmark" sub="Barge-in and first audio in Hindi, Tamil and Marathi under machine noise">
              {data.benchmark.has_valid_run ? (
                <p>A run on native-speaker recordings is loaded. Its full report is in the repository under bench/results.</p>
              ) : (
                <Empty icon="hearing">
                  No valid run yet. The harness has only been run on synthetic placeholder speech to prove it works; those
                  figures are not results and are not shown here.
                </Empty>
              )}
            </Panel>
          </div>
          <p className="footnote t-body-s t-muted">{data.caveat}</p>
        </>
      )}
    </div>
  )
}
