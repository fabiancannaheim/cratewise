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

/** Hue of a Camelot number: the 12 positions go once around the colour wheel, so keys
 * that mix well (neighbours on the wheel) also look alike (docs/UI_PLAN.md 4.2). */
export function keyHue(code: string): number | null {
  const n = parseInt(code, 10)
  if (!(n >= 1 && n <= 12)) return null
  return (180 + (n - 1) * 30) % 360
}

/** CSS colour of a key: minor (A) a little darker than major (B). Theme-aware through
 * the --key-* variables in app.css. */
export function keyColor(code: string | null | undefined): string | null {
  if (!code) return null
  const h = keyHue(code)
  if (h === null) return null
  const l = code.toUpperCase().endsWith('A') ? 'var(--key-l-a)' : 'var(--key-l-b)'
  return `oklch(${l} var(--key-c) ${h})`
}

/** Harmonic mixing, same rule as core/keys.py: the same key, ±1 on the wheel, or the
 * relative major/minor. */
export function keysMix(a: string, b: string): boolean {
  const na = parseInt(a, 10)
  const nb = parseInt(b, 10)
  const la = a.slice(-1).toUpperCase()
  const lb = b.slice(-1).toUpperCase()
  if (!(na >= 1 && na <= 12 && nb >= 1 && nb <= 12)) return true
  if (la === lb) return [0, 1, 11].includes((((na - nb) % 12) + 12) % 12)
  return na === nb
}
