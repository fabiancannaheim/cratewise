// Small helpers shared by the Overview charts (docs/UI_PLAN.md 4.5, D-028).

import type { Counted } from './api'

/** Fill the gaps of an integer-valued series (years, BPM) with zeros. */
export function contiguous(data: Counted<number>[]): Counted<number>[] {
  if (!data.length) return []
  const have = new Map(data.map((d) => [d.value, d.n]))
  const lo = data[0].value
  const hi = data[data.length - 1].value
  const out: Counted<number>[] = []
  for (let v = lo; v <= hi; v++) out.push({ value: v, n: have.get(v) ?? 0 })
  return out
}

/** Round axis steps: 1, 2, 5 × 10^k, about `count` of them up to `max`. */
export function niceTicks(max: number, count = 3): number[] {
  if (max <= 0) return [0]
  const raw = max / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  const ticks: number[] = []
  for (let t = 0; t <= max + 1e-9; t += step) ticks.push(t)
  if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step)
  return ticks
}

/** A column with a rounded top and a square foot on the baseline. */
export function columnPath(x: number, y: number, w: number, h: number, r = 4): string {
  if (h <= 0 || w <= 0) return ''
  const rr = Math.min(r, w / 2, h)
  return `M${x},${y + h} V${y + rr} Q${x},${y} ${x + rr},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h} Z`
}

/** A bar growing to the right, rounded at its end. */
export function barPath(x: number, y: number, w: number, h: number, r = 4): string {
  if (h <= 0 || w <= 0) return ''
  const rr = Math.min(r, h / 2, w)
  return `M${x},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h - rr} Q${x + w},${y + h} ${x + w - rr},${y + h} H${x} Z`
}

export const pct = (n: number, total: number): string =>
  total ? `${(100 * n) / total < 1 && n > 0 ? '<1' : Math.round((100 * n) / total)} %` : '–'

/** Format colours follow the format, never its rank (fixed slots, validated palette). */
export const FORMAT_ORDER = ['mp3', 'flac', 'wav', 'aiff', 'm4a']
export function formatColor(ext: string): string {
  const i = FORMAT_ORDER.indexOf(ext.toLowerCase() === 'aif' ? 'aiff' : ext.toLowerCase())
  return i < 0 ? 'var(--series-other)' : `var(--series-${i + 1})`
}

/** Quality verdicts in a fixed order, coloured by state. */
export const QUALITY_ORDER = ['ok', 'low_bitrate', 'suspicious', 'fake_lossless', 'unknown']
export const QUALITY_COLOR: Record<string, string> = {
  ok: 'var(--ok-fill)',
  low_bitrate: 'var(--warn-fill)',
  suspicious: 'var(--serious)',
  fake_lossless: 'var(--bad-fill)',
  unknown: 'var(--series-other)',
}
