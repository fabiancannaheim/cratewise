// Uses the prototypes like a person with a keyboard and takes pictures. node prototypes/try.mjs <folder> [shots]
import { mkdirSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { join } from 'node:path'
import { chromium } from '@playwright/test'
import { channel } from '../e2e/servers.mjs'
const out = process.argv[2], url = pathToFileURL(join(out, 'index.html')).href
mkdirSync(join(out, 'shots'), { recursive: true })
const browser = await chromium.launch({ channel, args: ['--autoplay-policy=no-user-gesture-required', '--mute-audio'] })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 934 }, reducedMotion: process.argv[3] === 'motion' ? 'no-preference' : 'reduce' })
const open = async (hash, size) => {
  const p = await ctx.newPage()
  if (size) await p.setViewportSize(size)
  p.on('pageerror', (e) => console.log('ERROR', hash, e.message))
  p.on('console', (m) => m.type() === 'error' && console.log('console', hash, m.text().slice(0, 200)))
  await p.goto(`${url}#${hash}`)
  await p.waitForTimeout(500)
  return p
}
const shot = async (p, n) => { await p.waitForTimeout(250); await p.screenshot({ path: join(out, 'shots', `${n}.png`) }) }
const press = async (p, ...k) => { for (const x of k) { await p.keyboard.press(x); await p.waitForTimeout(60) } }
await Promise.all([
  (async () => {
    const p = await open('a/review'); await shot(p, 'a1-start'); await press(p, 'Enter'); await shot(p, 'a2-genre'); await press(p, 'Space', 'ArrowRight', 'y'); await p.waitForTimeout(300); await shot(p, 'a3-next')
    let n = 0; while (n < 60 && !(await p.getByText('Which recording is this?').count()) ) { await press(p, 'y'); n++ }
    await shot(p, 'a4-recording'); while (n < 90 && !(await p.getByText('That’s all of them').count())) { await press(p, 'y'); n++ }
    console.log('A answers until done', n); await shot(p, 'a5-end'); await press(p, 'z'); console.log('A undo back', await p.getByText('Which recording is this?').count())
    const l = await open('a/review'); await l.getByText('See them as a list').click(); await shot(l, 'a6-list')
    const o = await open('a/review'); await press(o, 'Enter', 'o'); await shot(o, 'a7-onebyone'); let k = 0; for (; k < 20; k++) await press(o, 'y'); console.log('A 20 single answers', await o.locator('.toast').innerText())
  })(),
  (async () => {
    const p = await open('b/review'); await shot(p, 'b1-wall'); await press(p, 'Space', 'ArrowRight', 'x', 'ArrowDown', 'x', 'ArrowRight', 'ArrowRight'); await shot(p, 'b2-out'); await press(p, 'Enter'); await shot(p, 'b3-next'); let n = 0; while (n < 40 && !(await p.getByText('The best match is chosen').count())) { await press(p, 'Enter'); n++ } await shot(p, 'b4-recording'); while (n < 60 && !(await p.getByText('Every crate').count())) { await press(p, 'Enter'); n++ } console.log('B answers', n); await shot(p, 'b5-end'); await press(p, 'z'); console.log('B undo', await p.locator('.wall').count())
  })(),
  (async () => {
    const p = await open('c/review'); await shot(p, 'c1-queue'); await press(p, 'Space', 'y', 'n', 'y', 'y'); console.log('C highlight', await p.locator('.ln.on').innerText(), '|', await p.locator('.stage h1').innerText()); await shot(p, 'c2-some'); for (let i = 0; i < 40; i++) { if (await p.getByText('Which recording is this?').count()) break; await press(p, 'a', 'y') } await shot(p, 'c3-recording'); await press(p, 'z'); console.log('C undo', await p.locator('.stage h2').innerText())
  })(),
  (async () => { for (const x of ['a', 'b', 'c']) { const p = await open(`${x}/library`); await press(p, 'ArrowDown', 'ArrowDown', 'Space'); await p.waitForTimeout(400); console.log(x, 'plays', await p.evaluate(() => document.querySelectorAll('.wave i').length)); await shot(p, `${x}-library`) } })(),
  (async () => { for (const [h, n, w, t] of [['a/review?n=none', 'a-none', 1440, 900], ['a/library?t=light&d=compact', 'a-lib-light-compact', 1280, 720], ['b/library?t=light', 'b-lib-light', 1280, 720], ['c/library?t=light&d=cozy', 'c-lib-light', 1280, 720], ['b/review?t=light&n=many', 'b-rev-light', 1920, 1080], ['c/review?t=light', 'c-rev-light', 1280, 720], ['a/library', 'a-lib-1920', 1920, 1080], ['c/library', 'c-lib-1920', 1920, 1080]]) { const p = await open(h, { width: w, height: t + 34 }); await shot(p, n); await p.close() } const p = await open('a/review?t=light', { width: 1280, height: 754 }); await press(p, 'Enter'); await shot(p, 'a-rev-light') })(),
])
await browser.close()
