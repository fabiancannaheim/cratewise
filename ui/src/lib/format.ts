// Display helpers.

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined) return ''
  const total = Math.round(s)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const sec = String(total % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`
}

export function longDuration(s: number): string {
  const h = s / 3600
  if (h >= 48) return `${Math.round(h / 24)} days`
  return h >= 1 ? `${h.toFixed(1)} hours` : `${Math.round(s / 60)} minutes`
}

export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return ''
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let v = n
  let i = 0
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000
    i++
  }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`
}

export function bpm(v: number | null | undefined): string {
  if (v === null || v === undefined) return ''
  return Number.isInteger(v) ? String(v) : v.toFixed(1)
}

export function num(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? '' : v.toFixed(digits)
}

/** Energy is stored 0–1 (rank within the library); shown as 0–10. */
/** Energy in a word: what it feels like next to the rest of the library. */
export function feel(e: number): string {
  return e < 0.25 ? 'Calm' : e < 0.5 ? 'Easy' : e < 0.75 ? 'Driving' : 'Intense'
}

export function energy(v: number | null | undefined): string {
  return v === null || v === undefined ? '' : (v * 10).toFixed(1)
}

/** "1 track", "12 tracks" */
export const plural = (n: number, one: string) => `${count(n)} ${one}${n === 1 ? '' : 's'}`

export function count(n: number): string {
  return n.toLocaleString()
}

/** "320 kbps" for lossy, "24-bit" for lossless. */
export function bitrate(t: {
  is_lossless: number | null
  bitrate_kbps: number | null
  bit_depth: number | null
  bitrate_mode?: string | null
}): string {
  if (t.is_lossless) return t.bit_depth ? `${t.bit_depth}-bit` : 'lossless'
  if (!t.bitrate_kbps) return ''
  return `${t.bitrate_kbps}${t.bitrate_mode === 'VBR' ? ' VBR' : ''}`
}

export function date(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

/** "14:05" */
export function time(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { timeStyle: 'short' })
}

/** "Today", "Yesterday", "Monday, 21 December" */
export function day(iso: string): string {
  const d = new Date(iso)
  const today = new Date()
  const ago = Math.round((new Date(today).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000)
  if (ago === 0) return 'Today'
  if (ago === 1) return 'Yesterday'
  return d.toLocaleDateString('en-GB', {
    weekday: ago < 7 ? 'long' : undefined,
    day: 'numeric',
    month: 'long',
    year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric',
  })
}

export function fileDate(ns: number | null | undefined): string {
  if (!ns) return ''
  return new Date(ns / 1e6).toLocaleDateString()
}

export const VERDICTS: Record<string, { label: string; tone: string; help: string }> = {
  ok: { label: 'OK', tone: 'ok', help: 'Sounds like its format promises.' },
  fake_lossless: {
    label: 'Fake lossless',
    tone: 'bad',
    help: 'A lossless file made from an MP3/AAC: it only sounds as good as that source.',
  },
  low_bitrate: {
    label: 'Low bitrate',
    tone: 'warn',
    help: 'Lossy file below club quality, or made from a lower-bitrate source.',
  },
  suspicious: {
    label: 'Suspicious',
    tone: 'warn',
    help: 'Lossless, but cut off around 20 kHz: maybe from a 320 kbps MP3, maybe just the master.',
  },
  unknown: { label: 'Unknown', tone: 'muted', help: 'Too quiet, dark or short to judge.' },
}

export function errorMessage(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

/** The note nearest to a frequency: 49 is "G" (A = 440 Hz). */
export function note(hz: number): string {
  return ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'][Math.round(69 + 12 * Math.log2(hz / 440)) % 12]
}
