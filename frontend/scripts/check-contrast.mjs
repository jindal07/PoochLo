// WCAG contrast check for the token pairs the UI relies on. Exits non-zero on a failure.
const lum = (hex) => {
  const n = parseInt(hex.slice(1), 16)
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
}
const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

// [label, foreground, background, minimum]
const pairs = [
  ['Ink on brand yellow (buttons, orb icon)', '#221b00', '#ffd600', 4.5],
  ['Body text on white', '#1f1b10', '#ffffff', 4.5],
  ['Muted text on white', '#4d4632', '#ffffff', 4.5],
  ['Muted text on container', '#4d4632', '#f6f3ea', 4.5],
  ['Muted text on highest container', '#4d4632', '#eae5d8', 4.5],
  ['Primary (gold ink) on white', '#705d00', '#ffffff', 4.5],
  ['Language badge', '#ffffff', '#3a3830', 4.5],
  ['LOTO confirmed text', '#0b3d1f', '#d7f2df', 4.5],
  ['Safe icon on white', '#1b6b3a', '#ffffff', 3],
  ['Fault code chip', '#93000a', '#ffdad6', 4.5],
  ['Error icon on white', '#ba1a1a', '#ffffff', 3],
  ['Hazard ink on white', '#1f1b10', '#ffffff', 4.5],
  ['Hazard stripe: ink vs yellow', '#1f1b10', '#ffd600', 3],
  ['Outline on white (borders, 3:1)', '#7f775f', '#ffffff', 3],
  ['Tip text on soft yellow', '#221b00', '#fff3b0', 4.5],
  ['Dark: ink on brand yellow', '#221b00', '#ffd600', 4.5],
  ['Dark: LOTO confirmed text', '#d7f2df', '#0f5229', 4.5],
]

let failed = 0
for (const [label, fg, bg, min] of pairs) {
  const r = ratio(fg, bg)
  const ok = r >= min
  if (!ok) failed++
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${r.toFixed(2).padStart(5)}:1  (min ${min})  ${label}`)
}
console.log(`\nFor reference, brand yellow as text on white: ${ratio('#ffd600', '#ffffff').toFixed(2)}:1 (never used as ink)`)
process.exit(failed ? 1 : 0)
