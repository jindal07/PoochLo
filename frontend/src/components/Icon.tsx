import type { CSSProperties } from 'react'
import type { IconName } from '../theme/icons'

interface Props {
  name: IconName
  size?: number
  filled?: boolean
  className?: string
  /** Passes through to M3E components that place an icon in a named slot. */
  slot?: string
  /** Icons are decorative by default; give a label only when the icon stands alone. */
  label?: string
}

export function Icon({ name, size, filled, className, slot, label }: Props) {
  const style = size ? ({ '--pl-icon-size': `${size}px` } as CSSProperties) : undefined
  return (
    <span
      className={className ? `pl-icon ${className}` : 'pl-icon'}
      data-filled={filled ? 'true' : undefined}
      style={style}
      slot={slot}
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? 'img' : undefined}
    >
      {name}
    </span>
  )
}
