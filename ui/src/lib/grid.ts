// The beat grid as a list of sections, as in core/grids.py: where a beat is, how fast it goes on from there, and which
// beat of the bar it is. Everything here gives a new list; nothing is saved.
import type { Beats } from './cues.svelte'

/** [a beat in ms, BPM, its place in the bar 1 to 4]. The first one also counts backwards. */
export type Section = [number, number, number]
export const MIN_BPM = 20
export const MAX_BPM = 400
const EARLY = 20 // a beat a hair before the start of the file still counts

const period = (s: Section) => 60000 / s[1]
const bar = (n: number) => (((n - 1) % 4) + 4) % 4 + 1
const ms3 = (n: number) => Math.round(n * 1000) / 1000

/** In order, the first one moved to the start of the song. Null: two of them are less than half a beat apart. */
export function clean(list: Section[]): Section[] | null {
  const out = list.map(([t, b, n]): Section => [ms3(t), ms3(b), n]).sort((a, b) => a[0] - b[0])
  if (out.some((s) => !(s[1] >= MIN_BPM && s[1] <= MAX_BPM))) return null
  const [t, b, n] = out[0]
  const back = Math.floor((t + EARLY) / (60000 / b))
  out[0] = [ms3(t - (back * 60000) / b), b, bar(n - back)]
  for (let i = 1; i < out.length; i++) if (out[i][0] - out[i - 1][0] < Math.min(period(out[i]), period(out[i - 1])) / 2) return null
  return out
}

export function beatsOf(list: Section[], seconds: number): Beats['beats'] {
  const out: Beats['beats'] = []
  list.forEach((s, i) => {
    const p = period(s)
    const stop = Math.min(seconds * 1000, i + 1 < list.length ? list[i + 1][0] - p / 2 : Infinity)
    for (let k = i ? 0 : -Math.floor((s[0] + EARLY) / p); s[0] + k * p <= stop; k++) out.push([Math.max(0, Math.round(s[0] + k * p)), bar(s[2] + k)])
  })
  return out
}

/** The section that plays at `ms`. */
export function sectionAt(list: Section[], ms: number): number {
  let i = 0
  while (i + 1 < list.length && list[i + 1][0] <= ms + 1) i++
  return i
}

/** The tempo most of the song has. */
export function mainBpm(list: Section[], seconds: number): number {
  const long = new Map<number, number>()
  list.forEach((s, i) => long.set(s[1], (long.get(s[1]) ?? 0) + (list[i + 1]?.[0] ?? Math.max(seconds * 1000, s[0] + period(s))) - (i ? s[0] : 0)))
  return [...long].sort((a, b) => b[1] - a[1])[0][0]
}

const put = (list: Section[], i: number, s: Section) => clean(list.map((x, k) => (k === i ? s : x)))

export const shift = (list: Section[], i: number, by: number) => put(list, i, [list[i][0] + by, list[i][1], list[i][2]])
/** Count on: the beat that was a "1" is now a "2" (by = 1). */
export const recount = (list: Section[], i: number, by: number) => put(list, i, [list[i][0], list[i][1], bar(list[i][2] + by)])

/** What is at `ms` is the first beat of a bar. */
export function oneAt(list: Section[], i: number, ms: number): Section[] | null {
  const k = Math.round((ms - list[i][0]) / period(list[i]))
  return put(list, i, [ms - k * period(list[i]), list[i][1], bar(1 - k)])
}

/** Another tempo; the beat at `anchor` stays where it is. */
export function tempo(list: Section[], i: number, anchor: number, bpm: number): Section[] | null {
  const k = Math.round((anchor - list[i][0]) / period(list[i]))
  const fixed = list[i][0] + k * period(list[i])
  // A section of its own begins where it began: from the fixed beat back to about there.
  const back = i ? Math.round((fixed - list[i][0]) / (60000 / bpm)) : 0
  return put(list, i, [fixed - (back * 60000) / bpm, bpm, bar(list[i][2] + k - back)])
}

export const FAR = 8 // beats between two moments that tell the tempo

/** The nearest beat belongs at `ms`: the tempo that makes it so, with the beat at `anchor` where it is. */
export function tempoFrom(list: Section[], i: number, anchor: number, ms: number): number | null {
  const n = Math.round((ms - anchor) / period(list[i]))
  return Math.abs(n) < FAR ? null : ms3(60000 / ((ms - anchor) / n))
}

/** From the beat nearest to `ms` on, a section of its own; it starts out as it was. */
export function split(list: Section[], ms: number): { list: Section[]; at: number } | null {
  const i = sectionAt(list, ms)
  const k = Math.round((ms - list[i][0]) / period(list[i]))
  const at = ms3(list[i][0] + k * period(list[i]))
  if (at <= 0 || list.some((s) => Math.abs(s[0] - at) < period(s) / 2)) return null
  const next = clean([...list, [at, list[i][1], bar(list[i][2] + k)]])
  return next && { list: next, at }
}

/** The one before goes on instead. */
export const join = (list: Section[], i: number) => clean(list.filter((_, k) => k !== i))

/** The tempo of a few taps, by the moments of the song they were at. */
export function tapped(at: number[]): number | null {
  if (at.length < 4) return null
  const gap = (at[at.length - 1] - at[0]) / (at.length - 1)
  const bpm = Math.round(600000 / gap) / 10
  return bpm >= MIN_BPM && bpm <= MAX_BPM ? bpm : null
}
