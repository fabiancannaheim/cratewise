import { defineConfig } from '@playwright/test'
import { channel, PORTS, server } from './e2e/servers.mjs'

// `npm run e2e` prepares a fresh demo library first (scripts/make_demo_library.py).
// Separate apps, so the projects can run at the same time.
const at = (name: keyof typeof PORTS) => ({ baseURL: `http://127.0.0.1:${PORTS[name]}` })

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  workers: 3, // more makes a 4-core laptop too slow for the time limits
  timeout: 30_000,
  expect: { timeout: process.env.SLOW ? 25_000 : 10_000 },
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    channel,
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    launchOptions: { args: ['--autoplay-policy=no-user-gesture-required', '--mute-audio'] },
  },
  projects: [
    { name: 'first-run', testMatch: 'first-run.spec.ts', use: at('first') },
    { name: 'flows', testMatch: 'flows.spec.ts', use: at('flows') },
    { name: 'a11y', testMatch: 'a11y.spec.ts', fullyParallel: true, use: at('view') },
    { name: 'big', testMatch: 'big.spec.ts', use: at('big') },
  ],
  webServer: (['first', 'flows', 'view', 'big'] as const).map((name) => ({
    ...server(name),
    url: `${server(name).url}/api/health`,
    timeout: 60_000,
    reuseExistingServer: false,
  })),
})
