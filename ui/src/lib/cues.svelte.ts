// Hot cues, memory points and loops (M34): their data, and the songs to prepare one after another.
import { api } from './api'
import { navigate } from './router.svelte'
import type { Section } from './grid'
import type { WaveData } from './waveform'

export const LETTERS = 'ABCDEFGH'
export const COLORS = ['green', 'aqua', 'blue', 'purple', 'pink', 'red', 'orange', 'yellow'] as const
export type Color = (typeof COLORS)[number]
export const NAMES = ['Intro', 'Break', 'Drop', 'Vocal', 'Outro']
export const LOOPS = [0.5, 1, 2, 4, 8, 16, 32]

export type Cue = {
  kind: 'hot' | 'memory'
  slot: number | null
  time_ms: number
  end_ms: number | null
  beats: number | null
  color: Color
  name: string
}

export type PartKind = 'intro' | 'groove' | 'break' | 'build' | 'drop' | 'outro'
/** A part of the song as Cratewise hears it: a guess, never saved as a cue by itself. */
export type Part = { kind: PartKind; start_ms: number; end_ms: number; bars: number; bass: boolean; level: number }
export const PARTS: Record<PartKind, { name: string; color: Color; what: string }> = {
  intro: { name: 'Intro', color: 'aqua', what: 'before the main sound starts' },
  groove: { name: 'Groove', color: 'blue', what: 'kick and bass play steadily' },
  break: { name: 'Break', color: 'purple', what: 'kick and bass are gone' },
  build: { name: 'Build-up', color: 'orange', what: 'still no bass, but it gets fuller up to the drop' },
  drop: { name: 'Drop', color: 'red', what: 'kick and bass come back with full force' },
  outro: { name: 'Outro', color: 'green', what: 'the main sound is over' },
}

export type Beats = {
  wave: WaveData
  per_second: number
  seconds: number
  bpm: number
  /** [time in ms, place in the bar 1 to 4] */
  beats: [number, number][]
  /** Where the tempo starts and changes: what `beats` are made of. */
  sections: Section[]
  grid: '' | 'own' | 'rekordbox' | 'hand'
  /** Kept in the library: set by the user, or imported from Rekordbox. */
  kept: boolean
  sure: boolean
  parts: Part[]
}

export const css = (c: Color) => `var(--cue-${c})`
export const same = (a: Cue, b: Cue) => a.kind === b.kind && (a.kind === 'hot' ? a.slot === b.slot : a.time_ms === b.time_ms)
export const order = (list: Cue[]) =>
  [...list].sort((a, b) => (a.slot ?? 99) - (b.slot ?? 99) || a.time_ms - b.time_ms)

export async function loadBeats(id: number): Promise<Beats> {
  const d = await api.get<Omit<Beats, 'wave'> & { capped: boolean; points: number; data: string }>(`/api/tracks/${id}/beats`)
  const all = Uint8Array.from(atob(d.data), (c) => c.charCodeAt(0))
  const n = d.points
  const band = (i: number) => all.subarray(i * n, (i + 1) * n)
  const wave = { seconds: n / d.per_second, capped: d.capped, points: n, peak: band(0), low: band(1), mid: band(2), high: band(3) }
  return { wave, per_second: d.per_second, seconds: d.seconds, bpm: d.bpm, beats: d.beats, sections: d.sections, grid: d.grid, kept: !!d.kept, sure: d.sure, parts: d.parts }
}

/** Index of the beat closest to `ms`, or -1 without a grid. */
export function nearest(beats: Beats['beats'], ms: number): number {
  if (!beats.length) return -1
  let lo = 0
  let hi = beats.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (beats[mid][0] < ms) lo = mid + 1
    else hi = mid
  }
  return lo > 0 && ms - beats[lo - 1][0] <= beats[lo][0] - ms ? lo - 1 : lo
}

const FIRST: PartKind[] = ['drop', 'outro', 'break', 'build', 'groove']

/** Hot cues for the starts of the parts, for the letters that are free, in the order of the song. Not for the beginning of
    the song (the player starts there anyway) and not where a cue is already. */
export function suggest(d: Beats, cues: Cue[]): Cue[] {
  const near = 30000 / (d.bpm || 120)
  const free = COLORS.map((_, i) => i).filter((i) => !cues.some((c) => c.slot === i))
  return d.parts
    .filter((p, i) => i > 0 && !cues.some((c) => Math.abs(c.time_ms - p.start_ms) < near))
    .sort((a, b) => FIRST.indexOf(a.kind) - FIRST.indexOf(b.kind) || a.start_ms - b.start_ms)
    .slice(0, free.length)
    .sort((a, b) => a.start_ms - b.start_ms)
    .map((p, i) => ({ kind: 'hot', slot: free[i], time_ms: p.start_ms, end_ms: null, beats: null, color: PARTS[p.kind].color, name: PARTS[p.kind].name }))
}

/** Where a loop of `n` beats that starts at `ms` ends. */
export function loopEnd(d: Beats, ms: number, n: number): number {
  const i = nearest(d.beats, ms)
  // From one beat to another: exactly the grid, also where the tempo changes.
  if (i >= 0 && Math.abs(d.beats[i][0] - ms) <= 2 && Number.isInteger(n) && d.beats[i + n]) return d.beats[i + n][0]
  return Math.round(ms + (n * 60000) / (d.bpm || 120))
}

/** How many cues each prepared song has, for the marks in lists. */
export const counts = $state<{ of: Record<number, number> }>({ of: {} })

export async function loadCounts(): Promise<void> {
  counts.of = await api.get<Record<number, number>>('/api/cues/counts').catch(() => counts.of)
}

export async function cuesOf(id: number): Promise<Cue[]> {
  return (await api.get<{ cues: Cue[] }>(`/api/tracks/${id}/cues`)).cues
}

const QUEUE = 'cratewise.cue-list'

/** The songs to prepare in one go. Kept until the program closes. */
export function queue(): number[] {
  try {
    const v: unknown = JSON.parse(sessionStorage.getItem(QUEUE) ?? '[]')
    return Array.isArray(v) ? v.filter((n) => Number.isInteger(n)) : []
  } catch {
    return []
  }
}

export function openCues(id: number, list: number[] = []): void {
  sessionStorage.setItem(QUEUE, JSON.stringify(list.length > 1 ? list : []))
  navigate('cues', { of: String(id) })
}
