// Hot cues, memory points and loops (M34): their data, and the songs to prepare one after another.
import { api } from './api'
import { navigate } from './router.svelte'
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

export type Beats = {
  wave: WaveData
  per_second: number
  seconds: number
  bpm: number
  /** [time in ms, place in the bar 1 to 4] */
  beats: [number, number][]
  grid: '' | 'own' | 'rekordbox'
  sure: boolean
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
  return { wave, per_second: d.per_second, seconds: d.seconds, bpm: d.bpm, beats: d.beats, grid: d.grid, sure: d.sure }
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
