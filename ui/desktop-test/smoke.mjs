// Drives the real desktop app on Windows: node desktop-test/smoke.mjs <Cratewise.exe>
// Uses a copy of the demo library's data (run `npm run e2e` once to make it).
import { execFileSync, spawn } from 'node:child_process'
import { cpSync, existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const exe = process.argv[2]
const shot = process.argv[3]
const home = mkdtempSync(join(tmpdir(), 'cratewise-desktop-'))
const demo = fileURLToPath(new URL('../../.demo/run/home-view', import.meta.url))
cpSync(demo, home, { recursive: true })

const PORT = 9333
const env = {
  ...process.env,
  CRATEWISE_HOME: home,
  PYTHON_KEYRING_BACKEND: 'keyring.backends.null.Keyring',
  WEBVIEW2_USER_DATA_FOLDER: join(home, 'webview'),
  WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${PORT}`,
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const results = []
function check(name, ok, detail = '') {
  results.push(ok)
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` (${detail})` : ''}`)
}
/** Processes started from this app's folder. */
function running() {
  const dir = exe.replace(/[\\/][^\\/]+$/, '').replaceAll("'", "''")
  const ps = `@(Get-Process Cratewise,Cratewise-server -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '${dir}*' }).Count`
  return Number(execFileSync('powershell', ['-NoProfile', '-Command', ps], { encoding: 'utf8' }))
}
async function until(what, ms = 20_000) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    try {
      const v = await what()
      if (v) return v
    } catch {
      /* not yet */
    }
    await sleep(100)
  }
  return null
}
async function open() {
  const begun = Date.now()
  const app = spawn(exe, [], { env, stdio: 'ignore' })
  const browser = await until(() => chromium.connectOverCDP(`http://127.0.0.1:${PORT}`), 30_000)
  if (!browser) throw new Error('The window did not open')
  const page = await until(() => browser.contexts()[0].pages().find((p) => p.url().startsWith('http://127.0.0.1:')), 60_000)
  if (!page) throw new Error('Cratewise did not appear: ' + browser.contexts()[0].pages().map((p) => p.url()))
  await page.getByRole('row').nth(3).waitFor()
  return { app, browser, page, ms: Date.now() - begun }
}
const ended = (app, ms) => until(() => app.exitCode !== null, ms)
/** What clicking the X does. */
const closeWindow = (app) => execFileSync('powershell', ['-NoProfile', '-Command', `[void](Get-Process -Id ${app.pid}).CloseMainWindow()`])

let app
try {
  let s = await open()
  app = s.app
  const { page } = s
  check('window shows the library', true, `${s.ms} ms`)
  const errors = []
  page.on('console', (m) => m.type() === 'error' && !/status of 404/.test(m.text()) && errors.push(m.text()))
  // A track without a cover answers 404 by design; anything else missing is an error.
  page.on('response', (r) => r.status() >= 400 && !/\/artwork/.test(r.url()) && errors.push(`${r.status()} ${r.url()}`))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.reload()
  await page.getByRole('row').nth(3).waitFor()

  await page.getByRole('row').nth(3).dblclick()
  await page.keyboard.press('Space')
  // The clock on the deck follows the sound: it only moves while audio is really played.
  const clock = () => page.locator('.clock strong').innerText()
  const first = await clock()
  const later = await until(async () => ((await clock()) !== first ? clock() : null), 10_000)
  check('a track plays', !!later, `${first} -> ${later}`)
  const wide = await page.evaluate(() => [...document.querySelectorAll('[role=grid]')].map((g) => g.scrollWidth - g.clientWidth))
  check('the list fits the window', Math.max(...wide) <= 0, `${wide} px too wide`)
  if (shot) await page.screenshot({ path: shot })
  const inked = await page.evaluate(() =>
    [...document.querySelectorAll('canvas')].filter((c) => c.width && c.getContext('2d')?.getImageData(0, 0, c.width, c.height).data.some((v) => v)).length,
  )
  check('waveforms are drawn', inked > 3, `${inked} canvases`)

  const refused = await page.evaluate(async () => {
    const out = {}
    for (const command of ['open_logs', 'retry', 'startup', 'plugin:opener|open_url', 'plugin:dialog|open'])
      out[command] = await window.__TAURI_INTERNALS__.invoke(command, { url: 'https://example.com', options: {} }).then(
        () => 'ALLOWED',
        () => 'refused',
      )
    return out
  })
  check('the page may only ask for a folder', !Object.values(refused).includes('ALLOWED'), JSON.stringify(refused))

  await page.goto(page.url().replace(/#.*/, '') + '#/genres')
  await page.getByRole('heading', { name: 'Genres' }).first().waitFor()
  check('no errors in the page', errors.length === 0, errors.slice(0, 3).join(' | '))

  const second = spawn(exe, [], { env, stdio: 'ignore' })
  check('a second start hands over to the first', !!(await ended(second, 8000)))

  const processes = running()
  closeWindow(app)
  const t = Date.now()
  check('closing the window ends it', !!(await ended(app, 40_000)), `${Date.now() - t} ms`)
  check('nothing is left running', !!(await until(() => running() === 0, 5000)), `${processes} before`)
  await s.browser.close().catch(() => {})

  s = await open()
  app = s.app
  check('second start', true, `${s.ms} ms`)
  app.kill() // like a crash of the window
  check('a crash of the window ends the backend too', !!(await until(() => running() === 0, 15_000)))
} catch (e) {
  check('smoke test', false, String(e))
  app?.kill()
} finally {
  await sleep(500)
  if (existsSync(home)) rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 })
}
process.exit(results.every(Boolean) ? 0 : 1)
