// A real update on Windows: node desktop-test/update.mjs <installed Cratewise.exe> <folder>
// <folder> has stable.json and the new installer; the installed copy was built to look at
// http://127.0.0.1:9444 with a test key (docs/PROGRESS.md, "Testing an update").
import { spawn } from 'node:child_process'
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { basename, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const [exe, folder] = process.argv.slice(2)
const home = mkdtempSync(join(tmpdir(), 'cratewise-update-'))
cpSync(fileURLToPath(new URL('../../.demo/run/home-view', import.meta.url)), home, { recursive: true })
const good = JSON.parse(readFileSync(join(folder, 'stable.json'), 'utf8'))
let list = good
const asked = []
const server = createServer((req, res) => {
  asked.push(req.url)
  if (req.url === '/stable.json') return res.end(JSON.stringify(list))
  const file = join(folder, basename(req.url))
  if (!existsSync(file)) return res.writeHead(404).end()
  res.end(readFileSync(file))
}).listen(9444, '127.0.0.1')

const env = {
  ...process.env,
  CRATEWISE_HOME: home,
  PYTHON_KEYRING_BACKEND: 'keyring.backends.null.Keyring',
  WEBVIEW2_USER_DATA_FOLDER: join(home, 'webview'),
  WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: '--remote-debugging-port=9333',
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const results = []
const check = (name, ok, detail = '') => (results.push(!!ok), console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` (${detail})` : ''}`))
async function until(what, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(250)) {
    const v = await what().catch(() => null)
    if (v) return v
  }
  return null
}
async function page() {
  const browser = await until(() => chromium.connectOverCDP('http://127.0.0.1:9333'), 90_000)
  return until(async () => browser.contexts()[0].pages().find((p) => p.url().startsWith('http://127.0.0.1:')), 60_000)
}

const app = spawn(exe, [], { env, stdio: 'ignore' })
try {
  let p = await page()
  const button = p.getByRole('button', { name: 'Update', exact: true })
  await button.waitFor({ timeout: 20_000 })
  check('the new version is offered', true)
  await button.click()
  await p.getByRole('dialog').waitFor()
  await p.screenshot({ path: 'screenshots/update.png' })

  // Someone swapped the file or the signature: nothing may happen.
  const w = good.platforms['windows-x86_64']
  writeFileSync(join(folder, 'swapped-setup.exe'), Buffer.concat([readFileSync(join(folder, basename(w.url))).subarray(0, 5_000_000), Buffer.from('changed')]))
  list = { ...good, platforms: { 'windows-x86_64': { ...w, url: 'http://127.0.0.1:9444/swapped-setup.exe' } } }
  await p.getByRole('button', { name: 'Update and restart' }).click()
  const alert = p.getByRole('dialog').getByRole('alert')
  await alert.waitFor({ timeout: 30_000 })
  check('a changed file is refused', app.exitCode === null, await alert.innerText())
  list = good

  await p.getByRole('button', { name: 'Update and restart' }).click()
  check('the old version ends', await until(async () => app.exitCode !== null, 120_000))
  await sleep(1500)
  p = await page()
  check('the new version starts by itself', !!p)
  const info = await until(() => p.evaluate(() => window.__TAURI_INTERNALS__.invoke('update_check')), 20_000)
  check('it is the new version, with nothing more to update', info?.current === good.version && !info.version, JSON.stringify(info))
  await p.getByRole('row').nth(3).waitFor({ timeout: 20_000 })
  check('the library is still there', true)
  check('the database was copied first', existsSync(join(home, 'data', 'cratewise.db.before-update')))
  await p.evaluate(() => 0)
} catch (e) {
  check('update test', false, String(e))
} finally {
  server.close()
  server.closeAllConnections()
  console.log('home', home)
}
process.exit(results.every(Boolean) ? 0 : 1)
