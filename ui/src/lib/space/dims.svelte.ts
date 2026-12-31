// What songs can be measured by (core/dimensions.py): names, ranges in words, and the way from a
// piece of a picture to the Library's filters and back.

import { api } from '../api'
import { bpmChange, energyChange, rangeText, yearChange } from '../facets.svelte'

export type Dim = {
  key: string
  name: string
  low: string
  high: string
  group: 'ear' | 'facts' | 'feel' | 'sound' | 'groove' | 'bass' | 'course'
  unit: string
  /** A place in the own library (0-1), not a number of its own. */
  place: boolean
  models: boolean
  step: number
  known: number
}
export type Axis = { key: string; lo: number; step: number; steps: number }
/** First and last step, both included. */
export type Span = [number, number]
type Changes = Record<string, string | null>

export const dims = $state<{ all: Dim[]; loaded: boolean }>({ all: [], loaded: false })
let asked: Promise<void> | null = null
export function loadDims(fresh = false): Promise<void> {
  if (fresh || !asked)
    asked = api.get<Dim[]>('/api/tracks/dimensions').then(
      (d) => {
        dims.all = d
        dims.loaded = true
      },
      () => void (asked = null),
    )
  return asked
}
/** The groups in the order they are shown, with their names. */
export const GROUPS: Record<Dim['group'], string> = { ear: 'Your ear', facts: 'Facts', feel: 'How it feels', sound: 'How it sounds', groove: 'Groove', bass: 'Bass', course: 'Course of the song' }

const MAP: Dim = { key: 'sound_x', name: 'Sound', low: '', high: '', group: 'sound', unit: '', place: true, models: true, step: 0.05, known: 0 }
export const dim = (key: string): Dim => dims.all.find((d) => d.key === key) ?? { ...MAP, key }
export const usable = () => dims.all.filter((d) => d.known > 0)

const round = (n: number) => String(Math.round(n * 1000) / 1000)
/** Everything the "dims" filter says, as key -> [from, to). */
function parsed(params: URLSearchParams): Map<string, [number, number]> {
  const out = new Map<string, [number, number]>()
  for (const part of (params.get('dims') ?? '').split(',').filter(Boolean)) {
    const [key, a, b] = part.split(':')
    out.set(key, [a ? Number(a) : -Infinity, b ? Number(b) : Infinity])
  }
  return out
}
function written(all: Map<string, [number, number]>): string | null {
  return [...all].filter(([, [a, b]]) => a > -Infinity || b < Infinity).map(([k, [a, b]]) => `${k}:${a === -Infinity ? '' : round(a)}:${b === Infinity ? '' : round(b)}`).join(',') || null
}

/** The filters for a piece between these steps; null: no limit in that direction. The outermost
 * steps also hold what lies beyond them. */
export function changes(params: URLSearchParams, axes: [Axis, Span | null][]): Changes {
  const out: Changes = {}
  const own = parsed(params)
  const box = [0, 0, 1, 1]
  for (const [a, span] of axes) {
    const open = [!span || span[0] <= 0, !span || span[1] >= a.steps - 1]
    const lo = a.lo + (span?.[0] ?? 0) * a.step
    const hi = a.lo + ((span?.[1] ?? 0) + 1) * a.step
    const all = open[0] && open[1]
    if (a.key === 'bpm') {
      Object.assign(out, bpmChange(all ? null : [lo + 0.5, hi - 0.5]))
      if (open[0]) out.bpm_min = null
      if (open[1]) out.bpm_max = null
    } else if (a.key === 'year') {
      Object.assign(out, yearChange(all ? null : [lo + 0.5, hi - 0.5]))
      if (open[0]) out.year_min = null
      if (open[1]) out.year_max = null
    } else if (a.key === 'energy') Object.assign(out, energyChange(all ? null : span))
    else if (a.key.startsWith('sound_')) {
      const at = a.key === 'sound_x' ? 0 : 1
      if (span) [box[at], box[at + 2]] = [span[0] / a.steps, (span[1] + 1) / a.steps]
      out.sound_box = box.join() === '0,0,1,1' ? null : box.map(round).join(',')
    } else if (all) own.delete(a.key)
    else own.set(a.key, [open[0] ? -Infinity : lo, open[1] ? Infinity : hi])
  }
  if (axes.some(([a]) => !['bpm', 'year', 'energy', 'sound_x', 'sound_y'].includes(a.key))) out.dims = written(own)
  return out
}

/** What the filters say about this direction, in steps. */
export function spanOf(params: URLSearchParams, a: Axis): Span | null {
  const n = (k: string) => (params.has(k) ? Number(params.get(k)) : null)
  let from: number | null = null
  let to: number | null = null
  if (a.key === 'bpm' || a.key === 'year') {
    from = n(`${a.key}_min`)
    to = n(`${a.key}_max`)
    if (a.key === 'year' && to !== null) to += 0.49
    if (a.key === 'year' && from !== null) from -= 0.5
    if (a.key === 'bpm' && from !== null) from = Math.ceil(from - 0.001) - 0.5
  } else if (a.key === 'energy') {
    from = n('energy_min')
    to = n('energy_max')
    if (to !== null) to -= 0.001
  } else if (a.key.startsWith('sound_')) {
    const box = (params.get('sound_box') ?? '').split(',').map(Number)
    const at = a.key === 'sound_x' ? 0 : 1
    if (box.length === 4 && box.every(Number.isFinite)) [from, to] = [box[at], box[at + 2] - 0.001]
  } else {
    const r = parsed(params).get(a.key)
    if (r) [from, to] = [r[0] === -Infinity ? null : r[0], r[1] === Infinity ? null : r[1] - a.step / 100]
  }
  if (from === null && to === null) return null
  const step = (v: number) => Math.max(0, Math.min(a.steps - 1, Math.floor((v - a.lo) / a.step + 1e-4)))
  return [from === null ? 0 : step(from), to === null ? a.steps - 1 : step(to)]
}

/** One limit in words: "122–126 BPM", "Dark 80–100 %". */
export function spanText(a: Axis, s: Span): string {
  const d = dim(a.key)
  if (a.key.startsWith('sound_')) return ''
  if (a.key === 'energy') return `Energy ${s[0]}–${s[1] + 1}`
  if (d.place) return `${d.name} ${Math.round(s[0] * a.step * 100)}–${Math.round((s[1] + 1) * a.step * 100)} %`
  const whole = a.step === 1
  const from = a.lo + s[0] * a.step + (whole ? 0.5 : 0)
  const to = a.lo + (s[1] + 1) * a.step - (whole ? 0.5 : 0)
  const text = rangeText([s[0] <= 0 ? -Infinity : from, s[1] >= a.steps - 1 ? Infinity : to], d.unit)
  return d.unit === 'BPM' || a.key === 'year' ? text : `${d.name} ${text}`
}

/** The filters on sound and feeling in words, for the filter bar. */
export function dimTexts(params: URLSearchParams): string[] {
  return [...parsed(params)].map(([key, [a, b]]) => {
    const d = dim(key)
    const n = (v: number) => (d.place ? Math.round(v * 100) : v)
    return `${d.name} ${rangeText([a === -Infinity ? (d.place ? 0 : a) : n(a), b === Infinity ? (d.place ? 100 : b) : n(b)], d.place ? '%' : d.unit)}`
  })
}
/** For a slider: from and to in the dimension's own numbers. */
export const limits = (params: URLSearchParams, key: string): [number, number] | null => parsed(params).get(key) ?? null
export function limitChange(params: URLSearchParams, key: string, to: [number, number] | null): Changes {
  const all = parsed(params)
  if (to) all.set(key, to)
  else all.delete(key)
  return { dims: written(all) }
}
/** Marks along an axis: where, and what to write there. */
export function marks(a: Axis, room: number): { at: number; text: string }[] {
  const d = dim(a.key)
  if (a.key.startsWith('sound_')) return []
  if (d.place) return [{ at: 0.02, text: d.low }, { at: 0.98, text: d.high }]
  const whole = a.lo + a.steps * a.step
  const every = [0.5, 1, 2, 5, 10, 20, 50].find((e) => e >= a.step && ((whole - a.lo) / e) * 46 < room) ?? 50
  const out: { at: number; text: string }[] = []
  const offset = a.step >= 1 ? 0 : a.step / 2
  for (let v = Math.ceil(a.lo / every) * every; v < whole; v += every) out.push({ at: (v + offset - a.lo) / (a.steps * a.step), text: String(v) })
  return out
}
