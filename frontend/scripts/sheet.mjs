// Contact sheet: node scripts/sheet.mjs <out.png> <cellWidth> <img...>
import { chromium } from 'playwright'
import { readFileSync } from 'node:fs'
const [out, cell, ...imgs] = process.argv.slice(2)
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: Number(cell) * imgs.length + 8 * (imgs.length + 1), height: 400 } })
const tags = imgs.map((f) => `<img style="width:${cell}px;display:block;border:1px solid #999" src="data:image/png;base64,${readFileSync(f).toString('base64')}">`).join('')
await p.setContent(`<body style="margin:0;background:#888"><div id="s" style="display:inline-flex;gap:8px;padding:8px;align-items:flex-start">${tags}</div></body>`)
await p.locator('#s').screenshot({ path: out })
await b.close()
