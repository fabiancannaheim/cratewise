// How to start Cratewise on the demo library. Shared by the tests and the screenshots.
import { fileURLToPath } from 'node:url'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const run = fileURLToPath(new URL('../../.demo/run', import.meta.url))

export const PORTS = { flows: 8801, view: 8802, first: 8803, shots: 8804, big: 8805 }
const HOMES = { flows: 'home', view: 'home-view', first: 'home-first', shots: 'home-view', big: 'home-big' }

/** @param {keyof typeof PORTS} name */
export function server(name) {
  return {
    // --no-sync: "npm run demo" did that; four at once get in each other's way on Windows.
    command: `uv run --no-sync cratewise serve --no-open --port ${PORTS[name]}`,
    url: `http://127.0.0.1:${PORTS[name]}`,
    cwd: repo,
    env: {
      CRATEWISE_HOME: `${run}/${HOMES[name]}`,
      // Never the keys in this computer's own password store.
      // A folder that plays the USB stick.
      CRATEWISE_STICKS: name === 'flows' ? `${run}/STICK` : `${run}/STICK-view`,
      // Never the sounds of this computer.
      CRATEWISE_SAMPLES: `${run}/samples`,
      // Never this computer's Ableton Live.
      CRATEWISE_LIVE_SET: `${repo}/ui/e2e/empty-set.xml`,
      // Looks like a key, isn't one. No test starts a question.
      CRATEWISE_ANTHROPIC: 'not-a-key',
      PYTHON_KEYRING_BACKEND: 'keyring.backends.null.Keyring',
    },
  }
}

/** The folder with a few files for the first-run test. */
export const FIRST_MUSIC = `${run}/first`

// On Windows the installed Edge is used, so nothing has to be downloaded.
export const channel = process.platform === 'win32' && !process.env.CI ? 'msedge' : undefined
