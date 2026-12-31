// Thumbnail waveforms for the track list, asked for in batches while scrolling.
// Only waveforms the analysis already stored: scrolling never starts decoding audio.

import { api } from './api'

const have = new Map<number, Uint8Array | null>()
const waiting = new Map<number, ((w: Uint8Array | null) => void)[]>()
let timer: ReturnType<typeof setTimeout> | undefined

async function flush() {
  timer = undefined
  const batch = [...waiting.entries()].slice(0, 200)
  for (const [id] of batch) waiting.delete(id)
  if (waiting.size) timer = setTimeout(flush, 0)
  let got: Record<string, string> = {}
  try {
    got = await api.get<Record<string, string>>('/api/tracks/waveforms', { ids: batch.map(([id]) => String(id)) })
  } catch {
    // no thumbnails this time; the next visit asks again
    for (const [, done] of batch) for (const f of done) f(null)
    return
  }
  for (const [id, done] of batch) {
    const w = got[id] ? Uint8Array.from(atob(got[id]), (c) => c.charCodeAt(0)) : null
    have.set(id, w)
    for (const f of done) f(w)
  }
  if (have.size > 5000) for (const id of [...have.keys()].slice(0, 1000)) have.delete(id)
}

/** low, mid, high after each other, 100 values each; null if there is none yet. */
export function smallWave(id: number): Promise<Uint8Array | null> {
  const w = have.get(id)
  if (w) return Promise.resolve(w)
  return new Promise((done) => {
    waiting.set(id, [...(waiting.get(id) ?? []), done])
    timer ??= setTimeout(flush, 60)
  })
}
