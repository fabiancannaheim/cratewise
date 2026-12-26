/** New versions of the desktop app: looked for once a day unless switched off in Settings. */
import { api, type Settings } from './api'
import { checkForUpdate, inDesktopApp, installUpdate, type UpdateInfo } from './desktop'

const DAY = 24 * 3600_000

export const updates = $state({
  info: null as UpdateInfo | null,
  open: false, // the dialog with the notes
  busy: false,
  error: null as string | null,
})

export async function lookForUpdate() {
  updates.error = null
  try {
    updates.info = await checkForUpdate()
  } catch (e) {
    updates.error = String(e)
  }
}

export function watchForUpdates(): () => void {
  if (!inDesktopApp) return () => {}
  const look = async () => {
    try {
      const { config } = await api.get<Settings>('/api/settings')
      if (config?.updates.check) await lookForUpdate()
    } catch {
      /* the next look is tomorrow */
    }
  }
  void look()
  const timer = setInterval(look, DAY)
  return () => clearInterval(timer)
}

export async function update() {
  updates.busy = true
  updates.error = null
  try {
    await installUpdate()
  } catch (e) {
    updates.error = String(e)
    updates.busy = false
  }
}
