// Renders the PWA icons from public/favicon.svg: node scripts/make-icons.mjs [squareSvgForMaskable]
import { chromium } from 'playwright'
import { readFileSync } from 'node:fs'
const rounded = readFileSync('public/favicon.svg', 'utf8')
const square = process.argv[2] ? readFileSync(process.argv[2], 'utf8') : rounded.replace(/rx="\d+"/, 'rx="0"')
const b = await chromium.launch()
for (const [file, size, svg, pad] of [
  ['icon-192.png', 192, rounded, 0],
  ['icon-512.png', 512, rounded, 0],
  ['icon-maskable-512.png', 512, square, 0],
]) {
  const p = await b.newPage({ viewport: { width: size, height: size } })
  await p.setContent(`<body style="margin:0;background:transparent"><div style="width:${size}px;height:${size}px;padding:${pad}px;box-sizing:border-box">${svg}</div></body>`)
  await p.screenshot({ path: `public/${file}`, omitBackground: true })
  await p.close()
}
await b.close()
