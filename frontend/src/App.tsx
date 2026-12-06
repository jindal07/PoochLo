import { M3eNavBar, M3eNavItem } from '@m3e/react/nav-bar'
import { M3eNavRail } from '@m3e/react/nav-rail'
import { M3eTheme } from '@m3e/react/theme'
import { lazy, Suspense, useEffect, useSyncExternalStore } from 'react'
import { BrowserRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Icon } from './components/Icon'
import { useWindowClass } from './hooks/useWindowClass'
import { ApprovalsPage } from './pages/Approvals'
import { LivePage } from './pages/Live'
import { SettingsPage } from './pages/Settings'
import { TrialPage } from './pages/Trial'
import { useSettings } from './session/settings'
import { useSession } from './session/store'
import type { IconName } from './theme/icons'

// The charting library is large; load it only when the Results page is opened.
const DashboardPage = lazy(() => import('./pages/Dashboard').then((m) => ({ default: m.DashboardPage })))

const DESTINATIONS: { path: string; label: string; icon: IconName }[] = [
  { path: '/', label: 'Live', icon: 'mic' },
  { path: '/approvals', label: 'Fix notes', icon: 'fact_check' },
  { path: '/dashboard', label: 'Results', icon: 'monitoring' },
  { path: '/trial', label: 'Trial', icon: 'science' },
  { path: '/settings', label: 'Settings', icon: 'settings' },
]

const darkQuery = window.matchMedia('(prefers-color-scheme: dark)')

function usePrefersDark() {
  return useSyncExternalStore(
    (cb) => {
      darkQuery.addEventListener('change', cb)
      return () => darkQuery.removeEventListener('change', cb)
    },
    () => darkQuery.matches,
  )
}

function Shell() {
  const wc = useWindowClass()
  const location = useLocation()
  const navigate = useNavigate()
  const live = useSession((s) => s.status === 'live')
  const pendingNotes = useSession((s) => s.fixNotes.filter((n) => n.status === 'pending_approval').length)

  const compact = wc === 'compact'
  // On a phone the navigation bar gives way to the conversation while a session is live.
  const hideNav = compact && live && location.pathname === '/'

  const items = DESTINATIONS.map((d) => (
    <M3eNavItem key={d.path} selected={location.pathname === d.path} onClick={() => navigate(d.path + location.search)}>
      <Icon slot="icon" name={d.icon} />
      <Icon slot="selected-icon" name={d.icon} filled />
      {d.label}
      {d.path === '/approvals' && pendingNotes > 0 ? ` (${pendingNotes})` : ''}
    </M3eNavItem>
  ))

  return (
    <div className="shell" data-nav={hideNav ? 'none' : compact ? 'bar' : 'rail'}>
      {!compact && (
        <M3eNavRail className="shell__rail" aria-label="Main">
          {items}
        </M3eNavRail>
      )}
      <main className="shell__main">
        <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<LivePage />} />
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/trial" element={<TrialPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Routes>
        </Suspense>
      </main>
      {compact && !hideNav && (
        <M3eNavBar className="shell__bar" aria-label="Main">
          {items}
        </M3eNavBar>
      )}
    </div>
  )
}

export function App() {
  const theme = useSettings((s) => s.theme)
  const prefersDark = usePrefersDark()
  const scheme = theme === 'auto' ? (prefersDark ? 'dark' : 'light') : theme

  useEffect(() => {
    document.documentElement.dataset.scheme = scheme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', scheme === 'dark' ? '#16130b' : '#ffffff')
  }, [scheme])

  return (
    <M3eTheme color="#FFD600" variant="fidelity" scheme={scheme} motion="expressive">
      <div className="pl-root" data-scheme={scheme}>
        <BrowserRouter>
          <Shell />
        </BrowserRouter>
      </div>
    </M3eTheme>
  )
}
