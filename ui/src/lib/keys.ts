// Key notation for display. Keys are stored as Camelot codes ("8A"); the user picks how
// they are shown (Settings → Display), e.g. "Am" like Rekordbox's default.

import { prefs } from './prefs.svelte'

export type KeyNotation = 'camelot' | 'musical' | 'openkey'

export const KEY_NOTATIONS: { id: KeyNotation; label: string; example: string }[] = [
  { id: 'camelot', label: 'Camelot', example: '8A, 3B' },
  { id: 'musical', label: 'Musical (like Rekordbox)', example: 'Am, Db' },
  { id: 'openkey', label: 'Open Key (like Traktor)', example: '1m, 8d' },
]

export const MUSICAL: Record<string, string> = {
  '1A': 'Abm', '2A': 'Ebm', '3A': 'Bbm', '4A': 'Fm', '5A': 'Cm', '6A': 'Gm',
  '7A': 'Dm', '8A': 'Am', '9A': 'Em', '10A': 'Bm', '11A': 'F#m', '12A': 'Dbm',
  '1B': 'B', '2B': 'F#', '3B': 'Db', '4B': 'Ab', '5B': 'Eb', '6B': 'Bb',
  '7B': 'F', '8B': 'C', '9B': 'G', '10B': 'D', '11B': 'A', '12B': 'E',
} // prettier-ignore

export function openKey(code: string): string {
  const n = parseInt(code, 10)
  return `${((n - 8 + 12) % 12) + 1}${code.endsWith('A') ? 'm' : 'd'}`
}

/** A Camelot code shown in the given notation (default: the user's choice). */
export function showKey(code: string | null | undefined, notation: KeyNotation = prefs.keyNotation): string {
  if (!code) return ''
  if (!MUSICAL[code]) return code
  if (notation === 'musical') return MUSICAL[code]
  if (notation === 'openkey') return openKey(code)
  return code
}
