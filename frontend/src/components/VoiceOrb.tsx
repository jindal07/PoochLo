import { useEffect, useRef } from 'react'
import type { OrbState } from '../protocol'
import { levels } from '../session/transport'
import type { IconName } from '../theme/icons'
import { Icon } from './Icon'

// The orb is a rounded polygon whose lobe count, depth, spin and fill change
// with the conversation state, in the spirit of Material 3 Expressive shapes:
//   idle         soft circle, slow breathing
//   listening    12 shallow lobes that deepen with the mic level, with a ring
//   thinking     7-lobe "cookie" that rotates
//   speaking     8 deep lobes driven by the agent's audio level
//   interrupted  snaps back to a small outlined circle
// State is also shown by an icon and a text label, never by shape alone.

interface Target {
  lobes: number
  depth: number
  spin: number
  scale: number
  fill: number
  ring: number
}

const TARGETS: Record<OrbState, Target> = {
  idle: { lobes: 12, depth: 0, spin: 0, scale: 0.8, fill: 0.35, ring: 0 },
  listening: { lobes: 12, depth: 0.035, spin: 0.15, scale: 0.86, fill: 1, ring: 1 },
  thinking: { lobes: 7, depth: 0.1, spin: 1.3, scale: 0.78, fill: 0.55, ring: 0 },
  speaking: { lobes: 8, depth: 0.075, spin: 0.35, scale: 0.92, fill: 1, ring: 0 },
  interrupted: { lobes: 8, depth: 0, spin: 0, scale: 0.62, fill: 0, ring: 0 },
}

const ICONS: Record<OrbState, IconName> = {
  idle: 'mic',
  listening: 'hearing',
  thinking: 'more_horiz',
  speaking: 'graphic_eq',
  interrupted: 'front_hand',
}

function readColors(el: HTMLElement) {
  const cs = getComputedStyle(el)
  return {
    brand: cs.getPropertyValue('--pl-brand').trim() || '#ffd600',
    soft: cs.getPropertyValue('--pl-brand-soft').trim() || '#fff3b0',
    ink: cs.getPropertyValue('--md-sys-color-on-surface').trim() || '#1f1b10',
    outline: cs.getPropertyValue('--md-sys-color-outline').trim() || '#7f775f',
  }
}

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const n = parseInt(h.length === 3 ? [...h].map((c) => c + c).join('') : h, 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

function mix(a: string, b: string, t: number) {
  const [ar, ag, ab] = hexToRgb(a)
  const [br, bg, bb] = hexToRgb(b)
  const m = (x: number, y: number) => Math.round(x + (y - x) * t)
  return `rgb(${m(ar, br)}, ${m(ag, bg)}, ${m(ab, bb)})`
}

interface Props {
  state: OrbState
  label: string
  /** Rendered size in CSS pixels; the canvas scales for the device pixel ratio. */
  size?: number
}

export function VoiceOrb({ state, label, size = 240 }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const stateRef = useRef(state)
  stateRef.current = state

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 3)
    canvas.width = size * dpr
    canvas.height = size * dpr

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let colors = readColors(canvas)
    const recolor = window.setInterval(() => (colors = readColors(canvas)), 1000)

    const cur: Target = { ...TARGETS[stateRef.current] }
    let level = 0
    let rot = 0
    let ringPhase = 0
    let last = performance.now()
    let raf = 0

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const s = stateRef.current
      const target = TARGETS[s]

      // Ease towards the target. Lobe count can only change while the shape is
      // (nearly) a circle, so the outline never tears.
      const k = 1 - Math.exp(-dt * 9)
      const lobesDiffer = cur.lobes !== target.lobes
      const depthGoal = lobesDiffer ? 0 : target.depth
      cur.depth += (depthGoal - cur.depth) * (lobesDiffer ? 1 - Math.exp(-dt * 22) : k)
      if (lobesDiffer && cur.depth < 0.006) cur.lobes = target.lobes
      cur.scale += (target.scale - cur.scale) * k
      cur.fill += (target.fill - cur.fill) * k
      cur.ring += (target.ring - cur.ring) * k
      cur.spin += (target.spin - cur.spin) * k

      const raw = s === 'speaking' ? levels.agent : s === 'listening' ? levels.mic : 0
      level += (raw - level) * (1 - Math.exp(-dt * 14))
      if (!reduced) {
        rot += cur.spin * dt
        ringPhase = (ringPhase + dt * 0.9) % 1
      }

      const w = canvas.width
      const c = w / 2
      const breathe = reduced || s !== 'idle' ? 0 : Math.sin(now / 900) * 0.012
      const radius = c * (cur.scale + breathe + level * 0.06)
      const depth = cur.depth * (1 + level * 1.6)

      ctx.clearRect(0, 0, w, w)

      // Listening ring: expands outwards and fades.
      if (cur.ring > 0.02) {
        ctx.beginPath()
        ctx.arc(c, c, Math.min(c - 2 * dpr, radius * (1.04 + ringPhase * 0.14)), 0, Math.PI * 2)
        ctx.strokeStyle = colors.brand
        ctx.globalAlpha = cur.ring * (1 - ringPhase) * 0.9
        ctx.lineWidth = 3 * dpr
        ctx.stroke()
        ctx.globalAlpha = 1
      }

      ctx.beginPath()
      const steps = 180
      for (let i = 0; i <= steps; i++) {
        const a = (i / steps) * Math.PI * 2
        const r = Math.min(c - 1, radius * (1 + depth * Math.cos(cur.lobes * a + rot * cur.lobes)))
        const x = c + r * Math.cos(a + rot * 0.25)
        const y = c + r * Math.sin(a + rot * 0.25)
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      }
      ctx.closePath()
      ctx.fillStyle = mix(colors.soft, colors.brand, Math.max(0, Math.min(1, cur.fill)))
      ctx.globalAlpha = s === 'interrupted' ? Math.max(0, cur.fill) : 1
      ctx.fill()
      ctx.globalAlpha = 1
      if (s === 'interrupted') {
        ctx.strokeStyle = colors.ink
        ctx.lineWidth = 3 * dpr
        ctx.stroke()
      }

      raf = requestAnimationFrame(draw)
    }

    raf = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(raf)
      window.clearInterval(recolor)
    }
  }, [size])

  return (
    <div className="orb" data-state={state} style={{ width: size, height: size }}>
      <canvas ref={canvasRef} style={{ width: size, height: size }} aria-hidden="true" />
      <div className="orb__icon">
        <Icon name={ICONS[state]} size={Math.round(size * 0.2)} filled={state === 'speaking' || state === 'listening'} />
      </div>
      <span className="orb__sr" role="status" aria-live="polite">
        {label}
      </span>
    </div>
  )
}
