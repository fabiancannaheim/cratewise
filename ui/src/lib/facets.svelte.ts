// The numbers behind the Library's charts: `all` = the whole library, `now` = the tracks
// matching the current filters (each chart leaves out its own filter, see core/explore.py).

import { api, type Counted } from './api'

export type Facets = {
  total: number
  bpm: Counted<number>[]
  key: Counted[]
  year: Counted<number>[]
  energy: Counted<number>[]
  format: Counted[]
  quality: Counted[]
  genre: Counted<number>[]
  feel: Counted<number>[]
}

export const facets = $state<{ all: Facets | null; now: Facets | null; loading: boolean; error: boolean }>({
  all: null,
  now: null,
  loading: false,
  error: false,
})

let ticket = 0

/** Load the numbers for a Library query. `fresh`: the library itself changed. */
export async function loadFacets(query: string, fresh = false): Promise<void> {
  const mine = ++ticket
  facets.loading = true
  try {
    const all = !facets.all || fresh ? await api.get<Facets>('/api/tracks/facets') : facets.all
    const now = query ? await api.get<Facets>(`/api/tracks/facets?${query}`) : all
    if (mine !== ticket) return
    facets.all = all
    facets.now = now
    facets.error = false
  } catch {
    if (mine === ticket) facets.error = true
  } finally {
    if (mine === ticket) facets.loading = false
  }
}

export type Bin = { x: number; all: number; now: number }

/** Both series side by side, without gaps, from the first to the last value. */
export function bins(all: Counted<number>[], now: Counted<number>[], lo?: number, hi?: number): Bin[] {
  if (!all.length && lo === undefined) return []
  const a = new Map(all.map((d) => [d.value, d.n]))
  const b = new Map(now.map((d) => [d.value, d.n]))
  const from = lo ?? all[0].value
  const to = hi ?? all[all.length - 1].value
  return Array.from({ length: to - from + 1 }, (_, i) => ({ x: from + i, all: a.get(from + i) ?? 0, now: b.get(from + i) ?? 0 }))
}

export const byValue = (list: Counted[] | undefined): Record<string, number> =>
  Object.fromEntries((list ?? []).map((d) => [d.value, d.n]))

// ---------------------------------------------------------------- filters <-> charts
// The charts count whole numbers; "122" means everything that rounds to 122.

type Range = [number, number] | null
type Changes = Record<string, string | null>

export const bpmChange = (r: Range): Changes =>
  r ? { bpm_min: String(r[0] - 0.5), bpm_max: String(r[1] + 0.49) } : { bpm_min: null, bpm_max: null }
export const yearChange = (r: Range): Changes =>
  r ? { year_min: String(r[0]), year_max: String(r[1]) } : { year_min: null, year_max: null }
/** Energy: ten steps (0-9) on the chart, 0-1 in the API. */
export const energyChange = (r: Range): Changes =>
  r
    ? { energy_min: r[0] ? String(r[0] / 10) : null, energy_max: r[1] < 9 ? String((r[1] + 0.9999) / 10) : null }
    : { energy_min: null, energy_max: null }

function range(p: URLSearchParams, a: string, b: string, lo: (n: number) => number, hi: (n: number) => number): Range {
  if (!p.has(a) && !p.has(b)) return null
  return [p.has(a) ? lo(Number(p.get(a))) : -Infinity, p.has(b) ? hi(Number(p.get(b))) : Infinity]
}
export const bpmRange = (p: URLSearchParams) => range(p, 'bpm_min', 'bpm_max', (n) => Math.ceil(n - 0.001), (n) => Math.floor(n + 0.02))
export const yearRange = (p: URLSearchParams) => range(p, 'year_min', 'year_max', (n) => n, (n) => n)
export const energyRange = (p: URLSearchParams) =>
  range(p, 'energy_min', 'energy_max', (n) => Math.floor(n * 10 + 0.001), (n) => Math.ceil(n * 10 - 0.001) - 1)

export function rangeText(r: Range, unit = ''): string {
  if (!r) return ''
  const [a, b] = r
  const u = unit && ` ${unit}`
  const n = (v: number) => (v < 0 ? `−${-v}` : `${v}`) // a real minus: "−30 to −25"
  if (a === -Infinity) return `up to ${n(b)}${u}`
  if (b === Infinity) return `from ${n(a)}${u}`
  return a === b ? `${n(a)}${u}` : `${n(a)}${a < 0 || b < 0 ? ' to ' : '–'}${n(b)}${u}`
}
export function energyText(r: Range): string {
  return r ? `${Math.max(0, r[0])}–${Math.min(9, r[1]) + 1}` : ''
}
