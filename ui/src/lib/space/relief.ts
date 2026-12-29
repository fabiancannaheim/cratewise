// A song as a land (D-104): time from left to right, pitch from front to back, loudness upwards.
// Any piece of the song becomes a land in a millisecond or two, so the view can glide along with it.
import { api } from '../api'
import { gridU, gridV, NX, NY, withSlopes } from './gl'

export type Relief = {
  seconds: number
  step: number // seconds between two moments
  start: number // where the first one is
  bands: number
  low: number
  high: number
  capped: boolean
  n: number
  /** For every band the sum of all moments before, to average any piece at once. */
  sum: Float64Array
}

export async function loadRelief(id: number): Promise<Relief> {
  const d = await api.get<{ seconds: number; step: number; start: number; bands: number; low_hz: number; high_hz: number; capped: boolean; data: string }>(`/api/tracks/${id}/relief`)
  const all = Uint8Array.from(atob(d.data), (c) => c.charCodeAt(0))
  const n = all.length / d.bands
  const sum = new Float64Array((n + 1) * d.bands)
  for (let i = 0; i < n; i++) for (let b = 0; b < d.bands; b++) sum[(i + 1) * d.bands + b] = sum[i * d.bands + b] + all[i * d.bands + b] / 255
  return { seconds: d.seconds, step: d.step, start: d.start, bands: d.bands, low: d.low_hz, high: d.high_hz, capped: d.capped, n, sum }
}

/** The sum up to a place between two moments. */
function until(r: Relief, at: number, b: number): number {
  const x = Math.max(0, Math.min(r.n, at))
  const i = Math.min(r.n - 1, Math.floor(x))
  const lo = r.sum[i * r.bands + b]
  return lo + (r.sum[(i + 1) * r.bands + b] - lo) * (x - i)
}

const row = new Float32Array(NX * 256)
const flat = new Float32Array(NX * NY)
/** `seconds` of the song from `from` on, written into `out`. Before and after the song is nothing. */
export function terrain(r: Relief, from: number, seconds: number, out: Float32Array): Float32Array {
  const cell = (gridU(1) - gridU(0)) * seconds
  const half = Math.max(cell, r.step) / r.step / 2
  for (let k = 0; k < NX; k++) {
    const at = (from + gridU(k) * seconds - r.start) / r.step + 0.5
    const inside = at > -1 && at < r.n + 1
    for (let b = 0; b < r.bands; b++) row[b * NX + k] = inside ? (until(r, at + half, b) - until(r, at - half, b)) / (2 * half) : 0
  }
  for (let j = 0; j < NY; j++) {
    const v = gridV(j)
    const y = Math.max(0, Math.min(r.bands - 1.001, v * r.bands - 0.5))
    const b = Math.floor(y)
    const t = y - b
    // Beyond the lowest and the highest pitch the land runs out.
    const shore = Math.max(0, 1 - Math.max(-v, v - 1, 0) / 0.05)
    for (let k = 0; k < NX; k++) {
      const h = row[b * NX + k] * (1 - t) + row[(b + 1) * NX + k] * t
      flat[j * NX + k] = h ** 1.7 * shore
    }
  }
  return withSlopes(flat, out)
}

export const hzAt = (r: Relief, v: number) => r.low * (r.high / r.low) ** Math.max(0, Math.min(1, v))
export const vOf = (r: Relief, hz: number) => Math.log(hz / r.low) / Math.log(r.high / r.low)
