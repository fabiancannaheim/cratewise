// Data for the prototypes, from the demo library (npm run demo): invented songs with their
// covers, waveforms and sound. Run in ui/: node prototypes/export.mjs <folder>
import { spawn, spawnSync, execFile } from 'node:child_process'
import { mkdirSync, writeFileSync, readdirSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { server } from '../e2e/servers.mjs'

const out = process.argv[2]
const bin = fileURLToPath(new URL('../../src/cratewise/bin', import.meta.url))
const ffmpeg = readdirSync(bin, { recursive: true }).map(String).find((f) => /ffmpeg(\.exe)?$/.test(f))
const s = server('shots')
const [cmd, ...args] = s.command.split(' ')
const app = spawn(cmd, args, { cwd: s.cwd, env: { ...process.env, ...s.env }, stdio: 'ignore' })
try {
  for (let i = 0; i < 300; i++) {
    if (await fetch(`${s.url}/api/health`).then((r) => r.ok, () => false)) break
    await new Promise((r) => setTimeout(r, 200))
  }
  mkdirSync(join(out, 'media'), { recursive: true })
  const { items } = await fetch(`${s.url}/api/tracks?limit=200&sort=id`).then((r) => r.json())
  const songs = items.filter((t) => t.title && t.artist && t.bpm && t.key_camelot && !/Old laptop|unbekannt|track 0|AUDIO/i.test(t.path))
  const list = []
  const one = async (t) => {
    const w = await fetch(`${s.url}/api/tracks/${t.id}/waveform`).then((r) => r.json())
    if (t.has_artwork) writeFileSync(join(out, 'media', `${t.id}.jpg`), Buffer.from(await fetch(`${s.url}/api/tracks/${t.id}/artwork?size=512`).then((r) => r.arrayBuffer())))
    await promisify(execFile)(join(bin, ffmpeg), ['-y', '-v', 'error', '-i', t.path, '-vn', '-ac', '1', '-c:a', 'libopus', '-b:a', '40k', join(out, 'media', `${t.id}.ogg`)])
    list.push({ id: t.id, artist: t.artist, title: t.title, mix: t.mix, bpm: t.bpm, key: t.key_camelot, energy: t.energy, year: t.year, label: t.label, genre: (t.genre_names ?? '').split(',')[0].trim(), ext: t.ext, kbps: t.bitrate_kbps, lossless: !!t.is_lossless, quality: t.quality_verdict, dur: t.duration_s, art: !!t.has_artwork, points: w.points, wave: w.data })
  }
  const todo = [...songs]
  await Promise.all([0, 1, 2, 3].map(async () => { for (let t; (t = todo.shift()); ) await one(t) }))
  list.sort((a, b) => a.id - b.id)
  writeFileSync(join(out, 'data.js'), `window.DEMO = ${JSON.stringify(list)}\n`)
  console.log(`${list.length} songs`)
} finally {
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(app.pid), '/T', '/F'])
  else app.kill('SIGTERM')
}
