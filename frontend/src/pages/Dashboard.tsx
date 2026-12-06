import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ReactNode } from 'react'
import { Icon } from '../components/Icon'
import { isSimulatedMode } from '../session/controller'
import { useSettings } from '../session/settings'
import { ResultsPage } from './Results'
import type { IconName } from '../theme/icons'

// SIMULATED layout sample. These numbers exist only so the dashboard's design
// can be reviewed before any measurement has been taken. Stage I replaces this
// module's data with BigQuery results; until then every card carries a
// SIMULATED tag. Do not quote these values anywhere.
const SAMPLE = {
  ftfr: [
    { cohort: 'Seed baseline', value: 64, n: 39, simulated: true },
    { cohort: 'Control trial', value: 50, n: 16, simulated: true },
    { cohort: 'PoochLo trial', value: 81, n: 16, simulated: true },
  ],
  decision: [
    { cohort: 'Control', seconds: 212, n: 16 },
    { cohort: 'PoochLo', seconds: 74, n: 16 },
  ],
  ttfa: [
    { bucket: '<400', count: 6 },
    { bucket: '400', count: 21 },
    { bucket: '600', count: 34 },
    { bucket: '800', count: 19 },
    { bucket: '1000', count: 8 },
    { bucket: '1200+', count: 3 },
  ],
  barge: [
    { lang: 'Hindi', p50: 118, p90: 204, n: 12 },
    { lang: 'Tamil', p50: 126, p90: 231, n: 10 },
    { lang: 'Marathi', p50: 121, p90: 218, n: 10 },
  ],
  languages: [
    { lang: 'Hindi', share: 46 },
    { lang: 'Hinglish', share: 21 },
    { lang: 'Marathi', share: 17 },
    { lang: 'Tamil', share: 12 },
    { lang: 'English', share: 4 },
  ],
}

const INK = 'var(--md-sys-color-on-surface)'
const MUTED = 'var(--md-sys-color-on-surface-variant)'
const GRID = 'var(--md-sys-color-outline-variant)'
const BRAND = 'var(--pl-brand)'
const NEUTRAL = 'var(--md-sys-color-surface-container-highest)'

function Stat({ icon, label, value, unit, n, note }: { icon: IconName; label: string; value: string; unit?: string; n: number; note: string }) {
  return (
    <article className="stat">
      <header className="stat__head">
        <Icon name={icon} size={20} />
        <span className="t-label">{label}</span>
        <span className="pl-sim-tag">SIMULATED</span>
      </header>
      <p className="stat__value t-num">
        {value}
        {unit && <span className="stat__unit">{unit}</span>}
      </p>
      <p className="stat__foot t-body-s t-muted t-num">
        {note} · n={n}
      </p>
    </article>
  )
}

function Panel({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  return (
    <article className="panel">
      <header className="panel__head">
        <div>
          <h2 className="t-title">{title}</h2>
          <p className="t-body-s t-muted">{sub}</p>
        </div>
        <span className="pl-sim-tag">SIMULATED</span>
      </header>
      {children}
    </article>
  )
}

const tooltipStyle = {
  background: 'var(--md-sys-color-inverse-surface)',
  color: 'var(--md-sys-color-inverse-on-surface)',
  border: 'none',
  borderRadius: 12,
  fontSize: 13,
}

export function DashboardPage() {
  useSettings((x) => x.gatewayUrl + String(x.sameOriginGateway))
  // With a gateway connected, the page shows measurements only (pages/Results.tsx), never these samples.
  if (!isSimulatedMode()) return <ResultsPage />

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1 className="t-headline">Results</h1>
          <p className="t-muted">First-time fix, decision time and response latency, by cohort.</p>
        </div>
      </header>

      <div className="notice" role="note">
        <Icon name="science" size={22} />
        <p>
          <b>Layout sample, not results.</b> No benchmark or trial has run yet. Every figure on this page is a
          SIMULATED placeholder and will be replaced by measurements from BigQuery.
        </p>
      </div>

      <div className="stat-grid">
        <Stat icon="task_alt" label="First-time fix, PoochLo" value="81" unit="%" n={16} note="Trial cohort" />
        <Stat icon="task_alt" label="First-time fix, control" value="50" unit="%" n={16} note="Manual + WhatsApp export" />
        <Stat icon="timer" label="Median time to decision" value="74" unit="s" n={16} note="With PoochLo" />
        <Stat icon="speed" label="First audio, p50" value="640" unit="ms" n={91} note="All languages" />
      </div>

      <div className="panel-grid">
        <Panel title="First-time fix rate by cohort" sub="Closed corrective work orders with no repeat on the same asset and fault within 7 days">
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={SAMPLE.ftfr} margin={{ top: 24, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={GRID} />
                <XAxis dataKey="cohort" tick={{ fill: MUTED, fontSize: 12 }} axisLine={{ stroke: GRID }} tickLine={false} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fill: MUTED, fontSize: 12 }} axisLine={false} tickLine={false} />
                <Tooltip cursor={{ fill: 'transparent' }} contentStyle={tooltipStyle} itemStyle={{ color: 'inherit' }} />
                <Bar dataKey="value" name="First-time fix" unit="%" radius={[10, 10, 0, 0]} maxBarSize={72}>
                  {SAMPLE.ftfr.map((d) => (
                    <Cell key={d.cohort} fill={d.cohort === 'PoochLo trial' ? BRAND : NEUTRAL} stroke={INK} strokeWidth={d.cohort === 'PoochLo trial' ? 1.5 : 0} />
                  ))}
                  <LabelList dataKey="value" position="top" formatter={(v: unknown) => `${String(v)}%`} fill={INK} fontSize={13} fontWeight={600} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="panel__n t-body-s t-muted t-num">
            {SAMPLE.ftfr.map((d) => `${d.cohort} n=${d.n}`).join(' · ')}
          </p>
        </Panel>

        <Panel title="Time to decision" sub="Median seconds from reading the scenario to choosing a fix">
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={SAMPLE.decision} layout="vertical" margin={{ top: 8, right: 48, left: 8, bottom: 0 }}>
                <CartesianGrid horizontal={false} stroke={GRID} />
                <XAxis type="number" unit=" s" tick={{ fill: MUTED, fontSize: 12 }} axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="cohort" width={72} tick={{ fill: INK, fontSize: 13 }} axisLine={false} tickLine={false} />
                <Tooltip cursor={{ fill: 'transparent' }} contentStyle={tooltipStyle} itemStyle={{ color: 'inherit' }} />
                <Bar dataKey="seconds" name="Median" unit=" s" radius={[0, 10, 10, 0]} maxBarSize={44}>
                  {SAMPLE.decision.map((d) => (
                    <Cell key={d.cohort} fill={d.cohort === 'PoochLo' ? BRAND : NEUTRAL} stroke={INK} strokeWidth={d.cohort === 'PoochLo' ? 1.5 : 0} />
                  ))}
                  <LabelList dataKey="seconds" position="right" formatter={(v: unknown) => `${String(v)} s`} fill={INK} fontSize={13} fontWeight={600} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="panel__n t-body-s t-muted t-num">
            {SAMPLE.decision.map((d) => `${d.cohort} n=${d.n}`).join(' · ')}
          </p>
        </Panel>

        <Panel title="First-audio latency" sub="Turns by time from end of speech to first agent audio, in ms">
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={SAMPLE.ttfa} margin={{ top: 16, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={GRID} />
                <XAxis dataKey="bucket" tick={{ fill: MUTED, fontSize: 12 }} axisLine={{ stroke: GRID }} tickLine={false} />
                <YAxis tick={{ fill: MUTED, fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                <Tooltip cursor={{ fill: 'transparent' }} contentStyle={tooltipStyle} itemStyle={{ color: 'inherit' }} />
                <Bar dataKey="count" name="Turns" radius={[8, 8, 0, 0]}>
                  {SAMPLE.ttfa.map((d) => (
                    <Cell key={d.bucket} fill={d.bucket.startsWith('1') ? NEUTRAL : BRAND} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="panel__n t-body-s t-muted t-num">n=91 turns · target p50 ≤ 1000 ms · grey bars are over target</p>
        </Panel>

        <Panel title="Local barge-in stop at 5 dB SNR" sub="Speech onset to playback stopped, by language">
          <table className="table t-num">
            <thead>
              <tr>
                <th scope="col">Language</th>
                <th scope="col">p50</th>
                <th scope="col">p90</th>
                <th scope="col">n</th>
              </tr>
            </thead>
            <tbody>
              {SAMPLE.barge.map((r) => (
                <tr key={r.lang}>
                  <th scope="row">{r.lang}</th>
                  <td>{r.p50} ms</td>
                  <td>{r.p90} ms</td>
                  <td>{r.n}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="panel__n t-body-s t-muted">Target: p90 under 300 ms.</p>
        </Panel>

        <Panel title="Language mix" sub="Share of technician turns by detected language">
          <ul className="mix">
            {SAMPLE.languages.map((l) => (
              <li key={l.lang}>
                <span className="mix__label">{l.lang}</span>
                <span className="mix__track">
                  <span className="mix__fill" style={{ width: `${l.share}%` }} />
                </span>
                <span className="mix__value t-num">{l.share}%</span>
              </li>
            ))}
          </ul>
          <p className="panel__n t-body-s t-muted t-num">n=91 turns</p>
        </Panel>
      </div>

      <p className="footnote t-body-s t-muted">Small controlled trial, not a field deployment.</p>
    </div>
  )
}
