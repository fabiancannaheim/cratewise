// Display preferences shared by all pages, stored with the other UI settings in the
// database (`ui.*` settings), so they survive a different port or browser.

import { api } from './api'
import type { KeyNotation } from './keys'

export const prefs = $state<{ keyNotation: KeyNotation }>({ keyNotation: 'camelot' })

export async function loadPrefs() {
  try {
    const s = await api.get<Record<string, unknown>>('/api/ui-settings')
    const k = s.key_notation
    if (k === 'camelot' || k === 'musical' || k === 'openkey') prefs.keyNotation = k
  } catch {
    // keep defaults
  }
}

export async function setKeyNotation(k: KeyNotation) {
  prefs.keyNotation = k
  await api.put('/api/ui-settings/key_notation', k)
}
