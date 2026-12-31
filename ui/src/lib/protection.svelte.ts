// "Protect my files" (G0): while it is on, the server moves no file. The pages say so before
// somebody clicks, and lead to the switch.
import { api } from './api'

export const protection = $state<{ on: boolean | null }>({ on: null })

export async function loadProtection(): Promise<void> {
  try {
    protection.on = (await api.get<{ on: boolean }>('/api/protection')).on
  } catch {
    protection.on = null // unknown: the server still refuses what it has to
  }
}

export async function setProtection(on: boolean): Promise<void> {
  protection.on = (await api.put<{ on: boolean }>('/api/protection', { on })).on
}
