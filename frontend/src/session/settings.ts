import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Lang, VadMode } from '../protocol'

export type ThemeChoice = 'light' | 'dark' | 'auto'
export type Role = 'technician' | 'supervisor'

interface Settings {
  techId: string
  role: Role
  langHint: Lang | 'auto'
  vadMode: VadMode
  theme: ThemeChoice
  /** Empty means "use the gateway this page was served from, if there is one; otherwise simulate". */
  gatewayUrl: string
  /** Access code of a public deployment; arrives in the shared link as `?code=`. */
  accessCode: string
  /** True once the page has found a PoochLo gateway at its own origin. Not saved. */
  sameOriginGateway: boolean
  update(patch: Partial<Omit<Settings, 'update'>>): void
}

/** When the gateway serves this page (the deployed setup), talk to it without any configuration. */
export async function detectSameOriginGateway() {
  try {
    const res = await fetch('/api/health', { headers: { accept: 'application/json' } })
    const body = res.ok && res.headers.get('content-type')?.includes('json') ? await res.json() : null
    if (body?.ok && body.liveModel) useSettings.getState().update({ sameOriginGateway: true })
  } catch {
    // No gateway here (for example the Vite dev server): stay simulated unless one is configured.
  }
}

export const useSettings = create<Settings>()(
  persist(
    (set) => ({
      techId: 'ravi',
      role: 'technician',
      langHint: 'auto',
      vadMode: 'B',
      theme: 'light',
      gatewayUrl: '',
      accessCode: '',
      sameOriginGateway: false,
      update: (patch) => set(patch),
    }),
    {
      name: 'poochlo-settings',
      partialize: ({ sameOriginGateway: _detected, update: _update, ...saved }) => saved,
    },
  ),
)

// A shared link carries the access code once; after that the browser remembers it.
const linkCode = new URLSearchParams(window.location.search).get('code')
if (linkCode) useSettings.getState().update({ accessCode: linkCode.trim() })

/** Headers for gateway calls that write. */
export function authHeaders(): Record<string, string> {
  const code = useSettings.getState().accessCode
  return code ? { 'x-access-code': code } : {}
}
