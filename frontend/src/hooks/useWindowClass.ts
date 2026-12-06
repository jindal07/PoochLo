import { useSyncExternalStore } from 'react'

/** Material 3 window size classes. */
export type WindowClass = 'compact' | 'medium' | 'expanded' | 'large'

function current(): WindowClass {
  const w = window.innerWidth
  if (w < 600) return 'compact'
  if (w < 840) return 'medium'
  if (w < 1200) return 'expanded'
  return 'large'
}

function subscribe(cb: () => void) {
  window.addEventListener('resize', cb)
  return () => window.removeEventListener('resize', cb)
}

export function useWindowClass(): WindowClass {
  return useSyncExternalStore(subscribe, current)
}
