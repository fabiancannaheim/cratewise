// Screenshots of the demo library.
//   npm run shots -- --pages library,drawer --themes dark --sizes 1440x900,1024x700
// Defaults: all pages, both themes, 1440x900. Files go to ui/screenshots/<page>-<theme>-<size>.png.
// Needs the demo library: npm run demo
import { spawn, spawnSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import { parseArgs } from 'node:util'
import { chromium } from '@playwright/test'
import { BIG_PAGES, openPage, PAGES, THEMES } from '../e2e/pages.mjs'
import { channel, server } from '../e2e/servers.mjs'

const { values } = parseArgs({
  options: {
    pages: { type: 'string', default: Object.keys(PAGES).join(',') },
    themes: { type: 'string', default: THEMES.join(',') },
    sizes: { type: 'string', default: '1440x900' },
    out: { type: 'string', default: 'screenshots' },
    big: { type: 'boolean', default: false }, // the big made-up library (npm run demo:big)
  },
})
const pages = values.pages.split(',')
const unknown = pages.filter((p) => !(p in PAGES || (values.big && p in BIG_PAGES)))
if (unknown.length) {
  console.error(`Unknown page: ${unknown.join(', ')}. Known: ${Object.keys(PAGES).join(', ')}`)
  process.exit(1)
}

const s = server(values.big ? 'big' : 'shots')
const [cmd, ...args] = s.command.split(' ')
const app = spawn(cmd, args, { cwd: s.cwd, env: { ...process.env, ...s.env }, stdio: 'ignore' })
function stopApp() {
  // `uv run` starts Python as a child: on Windows the whole tree has to be ended.
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(app.pid), '/T', '/F'])
  else app.kill('SIGTERM')
}

/** @type {import('@playwright/test').Browser | undefined} */
let browser
try {
  for (let i = 0; ; i++) {
    if (await fetch(`${s.url}/api/health`).then((r) => r.ok, () => false)) break
    if (i > 100 || app.exitCode !== null) throw new Error('Cratewise did not start. Run: npm run demo')
    await new Promise((r) => setTimeout(r, 200))
  }
  const opened = (browser = await chromium.launch({ channel }))
  await mkdir(values.out, { recursive: true })
  const jobs = values.sizes.split(',').flatMap((size) =>
    values.themes.split(',').flatMap((theme) => pages.map((name) => ({ size, theme, name }))),
  )
  await Promise.all(
    [0, 1, 2].map(async () => {
      for (let job; (job = jobs.shift()); ) {
        const [width, height] = job.size.split('x').map(Number)
        const page = await opened.newPage({ viewport: { width, height }, reducedMotion: 'reduce' })
        await openPage(page, s.url, job.name, job.theme)
        const file = `${values.out}/${job.name}-${job.theme}-${job.size}.png`
        await page.screenshot({ path: file })
        console.log(file)
        await page.close()
      }
    }),
  )
} finally {
  await browser?.close()
  stopApp()
}
