import { M3eCircularProgressIndicator } from '@m3e/react/progress-indicator'
import { useSession } from '../session/store'
import { Icon } from './Icon'

function argSummary(args: Record<string, unknown>) {
  return Object.entries(args)
    .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join('  ')
}

export function ToolTimeline() {
  const tools = useSession((s) => s.tools)

  if (tools.length === 0) {
    return <p className="empty-note">Tool calls appear here as the agent looks things up or acts.</p>
  }

  return (
    <ol className="tools">
      {tools.map((t) => (
        <li key={t.callId} className="tools__row" data-status={t.status}>
          <span className="tools__status">
            {t.status === 'running' ? (
              <M3eCircularProgressIndicator indeterminate style={{ width: 20, height: 20 }} aria-label="Running" />
            ) : (
              <Icon
                name={t.status === 'ok' ? 'check_circle' : 'error'}
                size={20}
                filled
                label={t.status === 'ok' ? 'Succeeded' : 'Failed'}
              />
            )}
          </span>
          <span className="tools__body">
            <span className="tools__name t-mono">{t.name}</span>
            <span className="tools__args t-mono">{argSummary(t.args)}</span>
            {t.summary && <span className="tools__summary">{t.summary}</span>}
          </span>
          <span className="tools__ms t-num">{t.durationMs === undefined ? '…' : `${t.durationMs} ms`}</span>
        </li>
      ))}
    </ol>
  )
}
