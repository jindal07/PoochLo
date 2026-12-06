import type { ReactNode } from 'react'
import { Icon } from '../components/Icon'
import type { Lang, VadMode } from '../protocol'
import { useSettings, type Role, type ThemeChoice } from '../session/settings'
import type { IconName } from '../theme/icons'

interface Option<T extends string> {
  value: T
  label: string
  hint?: string
  icon?: IconName
}

function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: Option<T>[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} data-on={value === o.value || undefined} onClick={() => onChange(o.value)}>
          {o.icon && <Icon name={o.icon} size={20} />}
          {o.label}
          {o.hint && <small>{o.hint}</small>}
        </button>
      ))}
    </div>
  )
}

function Row({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <div className="set-row">
      <div className="set-row__text">
        <p className="set-row__title">{title}</p>
        {hint && <p className="t-body-s t-muted">{hint}</p>}
      </div>
      {children}
    </div>
  )
}

export function SettingsPage() {
  const s = useSettings()

  return (
    <div className="page page--narrow">
      <header className="page__head">
        <div>
          <h1 className="t-headline">Settings</h1>
          <p className="t-muted">Saved on this device.</p>
        </div>
      </header>

      <section className="panel">
        <h2 className="t-title">Technician</h2>
        <label className="field">
          <span className="t-label">Technician ID</span>
          <input value={s.techId} onChange={(e) => s.update({ techId: e.target.value })} autoComplete="off" />
        </label>
        <Row title="Role" hint="Supervisors can also approve fix notes.">
          <Segmented<Role>
            label="Role"
            value={s.role}
            onChange={(role) => s.update({ role })}
            options={[
              { value: 'technician', label: 'Technician', icon: 'engineering' },
              { value: 'supervisor', label: 'Supervisor', icon: 'verified_user' },
            ]}
          />
        </Row>
        <Row title="Language hint" hint="The agent still follows whatever language you speak.">
          <Segmented<Lang | 'auto'>
            label="Language hint"
            value={s.langHint}
            onChange={(langHint) => s.update({ langHint })}
            options={[
              { value: 'auto', label: 'Auto' },
              { value: 'hi', label: 'हिंदी' },
              { value: 'mr', label: 'मराठी' },
              { value: 'ta', label: 'தமிழ்' },
              { value: 'en', label: 'English' },
            ]}
          />
        </Row>
      </section>

      <section className="panel">
        <h2 className="t-title">Voice</h2>
        <Row title="Turn detection" hint="Mode B opens a turn only when this device hears speech, which resists plant noise.">
          <Segmented<VadMode>
            label="Turn detection mode"
            value={s.vadMode}
            onChange={(vadMode) => s.update({ vadMode })}
            options={[
              { value: 'B', label: 'B', hint: 'On device' },
              { value: 'A', label: 'A', hint: 'Server' },
            ]}
          />
        </Row>
        <label className="field">
          <span className="t-label">Gateway URL</span>
          <input
            value={s.gatewayUrl}
            onChange={(e) => s.update({ gatewayUrl: e.target.value })}
            placeholder="Leave empty for automatic"
            inputMode="url"
            autoComplete="off"
          />
          <span className="t-body-s t-muted">
            {s.gatewayUrl.trim() !== ''
              ? 'The Live page will open a real session against this gateway.'
              : s.sameOriginGateway
                ? 'Empty: using the gateway this page is served from. Sessions are real.'
                : 'Empty and no gateway found here: the Live page plays scripted, SIMULATED conversations.'}
          </span>
        </label>
        <label className="field">
          <span className="t-label">Access code</span>
          <input value={s.accessCode} onChange={(e) => s.update({ accessCode: e.target.value.trim() })} placeholder="Only for a public deployment" autoComplete="off" />
          <span className="t-body-s t-muted">Filled in automatically when you open a shared link. Needed to start a session or save anything.</span>
        </label>
      </section>

      <section className="panel">
        <h2 className="t-title">Appearance</h2>
        <Row title="Theme">
          <Segmented<ThemeChoice>
            label="Theme"
            value={s.theme}
            onChange={(theme) => s.update({ theme })}
            options={[
              { value: 'light', label: 'Light', icon: 'light_mode' },
              { value: 'dark', label: 'Dark', icon: 'dark_mode' },
              { value: 'auto', label: 'Auto', icon: 'brightness_auto' },
            ]}
          />
        </Row>
      </section>
    </div>
  )
}
