// Phase 1, checkpoint 1: three directions for Library with the drawer open, rendered with
// demo data. Throwaway pages, not part of the app. Run in ui/: node prototypes/build.mjs [a,b,c]
import { spawn, spawnSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'
import { channel, server } from '../e2e/servers.mjs'
import a from './deck.mjs'
import b from './sleeve.mjs'
import c from './index.mjs'

const all = { a: ['a-deck', a], b: ['b-sleeve', b], c: ['c-index', c] }
const want = (process.argv[2] ?? 'a,b,c').split(',')
const s = server('shots')
const [cmd, ...args] = s.command.split(' ')
const app = spawn(cmd, args, { cwd: s.cwd, env: { ...process.env, ...s.env }, stdio: 'ignore' })
const get = (p) => fetch(s.url + p).then((r) => r.json())
let browser
try {
  for (let i = 0; i < 150; i++) {
    if (await fetch(`${s.url}/api/health`).then((r) => r.ok, () => false)) break
    await new Promise((r) => setTimeout(r, 200))
  }
  const { items } = await get('/api/tracks?limit=200&sort=artist')
  const tracks = items.filter((t) => t.title && t.artist && !t.path.includes('Old laptop') && t.bpm >= 116 && t.bpm <= 128)
  const sel = tracks.find((t) => t.artist === 'Mira Volant' && t.has_artwork && t.key_camelot && t.energy > 0.3) ?? tracks[4]
  const start = Math.max(0, tracks.indexOf(sel) - 5)
  const list = tracks.slice(start, start + 24)
  const like = tracks.filter((t) => t.id !== sel.id && t.has_artwork && Math.abs(t.bpm - sel.bpm) < 5).slice(0, 5)
  const waves = {}
  for (const t of new Set([...list, sel, ...like])) {
    const w = await get(`/api/tracks/${t.id}/waveform`)
    const raw = Buffer.from(w.data, 'base64')
    waves[t.id] = { n: w.points, d: raw }
  }
  const data = { tracks: list, sel, like, waves, total: tracks.length, base: s.url }
  // The panel colour of B: the cover's average, darkened (the app does this in the player already).
  browser = await chromium.launch({ channel })
  const probe = await browser.newPage()
  await probe.goto(s.url)
  data.tint = await probe.evaluate(async (src) => {
    const img = new Image(); img.src = src; await img.decode()
    const c = document.createElement('canvas'); c.width = c.height = 1
    const x = c.getContext('2d'); x.drawImage(img, 0, 0, 1, 1)
    const [r, g, b] = x.getImageData(0, 0, 1, 1).data
    return `color-mix(in oklab, rgb(${r} ${g} ${b}) 55%, #101216)`
  }, `${s.url}/api/tracks/${sel.id}/artwork?size=64`)
  await probe.close()
  mkdirSync('screenshots/directions', { recursive: true })
  for (const k of want) {
    const [name, render] = all[k]
    const file = `screenshots/directions/${name}`
    const html = render(data)
    writeFileSync(`${file}.html`, html)
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    await page.setContent(html, { waitUntil: 'networkidle' })
    await page.evaluate(() => document.fonts.ready)
    await page.screenshot({ path: `${file}.png` })
    console.log(`${file}.png`, await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight].join('x')))
    await page.close()
  }
} finally {
  await browser?.close()
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(app.pid), '/T', '/F'])
  else app.kill('SIGTERM')
}
