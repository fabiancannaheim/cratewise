// Overview waveforms from the server (see src/cratewise/analyzers/waveform.py), cached
// in memory for the session.

export type WaveData = {
  seconds: number // how much of the file the waveform covers
  capped: boolean // the file is longer than that (very long mixes)
  points: number
  peak: Uint8Array
  low: Uint8Array
  mid: Uint8Array
  high: Uint8Array
}

const cache = new Map<number, Promise<WaveData>>()
const MAX_CACHED = 300

async function fetchWave(trackId: number): Promise<WaveData> {
  const resp = await fetch(`/api/tracks/${trackId}/waveform`)
  if (!resp.ok) {
    let msg = resp.statusText
    try {
      msg = (await resp.json()).detail ?? msg
    } catch {
      /* not JSON */
    }
    throw new Error(msg)
  }
  const d: { seconds: number; capped: boolean; points: number; data: string } = await resp.json()
  const bin = atob(d.data)
  const all = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) all[i] = bin.charCodeAt(i)
  const n = d.points
  return {
    seconds: d.seconds,
    capped: d.capped,
    points: n,
    peak: all.subarray(0, n),
    low: all.subarray(n, 2 * n),
    mid: all.subarray(2 * n, 3 * n),
    high: all.subarray(3 * n, 4 * n),
  }
}

export function loadWave(trackId: number): Promise<WaveData> {
  let p = cache.get(trackId)
  if (!p) {
    p = fetchWave(trackId)
    p.catch(() => cache.delete(trackId)) // try again next time
    cache.set(trackId, p)
    if (cache.size > MAX_CACHED) cache.delete(cache.keys().next().value!)
  }
  return p
}
