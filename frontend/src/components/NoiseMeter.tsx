import { useEffect, useRef } from 'react'
import { levels } from '../session/transport'
import { Icon } from './Icon'

const SEGMENTS = 16

/**
 * Live microphone level. It keeps the "loud plant" claim visible on screen:
 * the bar is high between utterances when the room is noisy.
 */
export function NoiseMeter() {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const bars = Array.from(el.children) as HTMLElement[]
    let shown = 0
    let raf = 0
    const tick = () => {
      shown += (levels.mic - shown) * 0.3
      const lit = Math.round(shown * SEGMENTS)
      bars.forEach((b, i) => b.toggleAttribute('data-on', i < lit))
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [])

  return (
    <div className="noise">
      <Icon name="volume_up" size={18} />
      <span className="t-label">Mic level</span>
      <div className="noise__bar" ref={ref} role="img" aria-label="Microphone input level">
        {Array.from({ length: SEGMENTS }, (_, i) => (
          <span key={i} data-zone={i >= SEGMENTS - 3 ? 'high' : undefined} />
        ))}
      </div>
    </div>
  )
}
