// Plays one song going over into the next (M37): two pieces on one clock, so their beats stay
// together. The first keeps the bass until the middle, then the second has it, as at the mixer.
import { api } from './api'
import { pause as pausePlayer, player } from './player.svelte'

export type MixSide = { start_s: number; seconds: number; tempo: number; at_s: number; by: 'cue' | 'part' | 'grid' | 'sound'; shift: number; low: number; high: number }
export type MixPlan = { bars: number; why: 'grid' | 'tempo' | null; bar_s: number; lead_s: number; blend_s: number; after_s: number; a: MixSide; b: MixSide }
export type Mix = { plan: MixPlan; a: AudioBuffer; b: AudioBuffer; seconds: number }

let ctx: AudioContext | null = null
const context = () => (ctx ??= new AudioContext())

async function piece(id: number, s: MixSide, signal: AbortSignal): Promise<AudioBuffer> {
  if (s.seconds <= 0) return context().createBuffer(2, 1, 44100)
  const resp = await fetch(`/api/tracks/${id}/clip?start_s=${s.start_s}&seconds=${s.seconds}&tempo=${s.tempo}`, { signal })
  if (!resp.ok) throw new Error((await resp.json().catch(() => null))?.detail ?? resp.statusText)
  return context().decodeAudioData(await resp.arrayBuffer())
}

/** Their beats are found in the background, in this order. */
export function getReady(songs: { id: number }[]): void {
  api.post('/api/transitions/ahead', { track_ids: songs.slice(0, 100).map((s) => s.id) }).catch(() => {}) // only saves waiting
}

export async function loadMix(a: number, b: number, opts: { bars: number; shift_a: number; shift_b: number }, signal: AbortSignal): Promise<Mix> {
  const plan = await api.get<MixPlan>(`/api/transitions/${a}/${b}?bars=${opts.bars}&shift_a=${opts.shift_a}&shift_b=${opts.shift_b}`)
  signal.throwIfAborted()
  const [x, y] = await Promise.all([piece(a, plan.a, signal), piece(b, plan.b, signal)])
  return { plan, a: x, b: y, seconds: plan.lead_s + plan.blend_s + plan.after_s }
}

type Points = [at: number, value: number][]
function level(points: Points, t: number): number {
  if (t <= points[0][0]) return points[0][1]
  for (let i = 1; i < points.length; i++) {
    const [[t0, v0], [t1, v1]] = [points[i - 1], points[i]]
    if (t < t1) return v0 + ((v1 - v0) * (t - t0)) / (t1 - t0)
  }
  return points.at(-1)![1]
}
/** Volume and bass (dB) of both songs over the transition. */
export function course(p: MixPlan): { a: { volume: Points; bass: Points }; b: { volume: Points; bass: Points } } {
  const [from, n] = [p.lead_s, p.blend_s]
  if (!n) {
    const cut = 0.01 // no click
    return {
      a: { volume: [[0, 1], [from - cut, 1], [from, 0]], bass: [[0, 0]] },
      b: { volume: [[from, 0], [from + cut, 1]], bass: [[0, 0]] },
    }
  }
  const [mid, swap] = [from + n / 2, Math.min(p.bar_s / 4, n / 4)]
  return {
    a: { volume: [[0, 1], [from + n * 0.6, 1], [from + n, 0]], bass: [[0, 0], [mid - swap, 0], [mid, -30]] },
    b: { volume: [[from, 0], [from + n * 0.4, 1]], bass: [[from, -30], [mid - swap, -30], [mid, 0]] },
  }
}

export const mixer = $state({ playing: false, at: 0 })
let current: Mix | null = null
let sources: AudioBufferSourceNode[] = []
let output: GainNode | null = null
let zero = 0 // the clock's time at which the transition began

export function position(): number {
  return mixer.playing && ctx && current ? Math.max(0, Math.min(ctx.currentTime - zero, current.seconds)) : mixer.at
}
function silence(): void {
  for (const s of sources) {
    s.onended = null
    s.stop()
  }
  sources = []
  output?.disconnect()
  output = null
}
export function stopMix(): void {
  mixer.at = position()
  mixer.playing = false
  silence()
}
export async function playMix(mix: Mix, at = 0): Promise<void> {
  silence()
  pausePlayer()
  const c = context()
  current = mix
  if (at >= mix.seconds - 0.05) at = 0
  mixer.at = at
  mixer.playing = true
  await c.resume()
  if (!mixer.playing || current !== mix || sources.length) return
  output = c.createGain()
  // Two songs at full level together would clip.
  output.gain.value = player.muted ? 0 : player.volume * 0.8
  output.connect(c.destination)
  const now = c.currentTime + 0.05
  zero = now - at
  const ways = course(mix.plan)
  for (const [buffer, begins, way] of [[mix.a, 0, ways.a], [mix.b, mix.plan.lead_s, ways.b]] as const) {
    const offset = Math.max(0, at - begins)
    if (offset >= buffer.duration) continue
    const source = c.createBufferSource()
    const bass = c.createBiquadFilter()
    const volume = c.createGain()
    source.buffer = buffer
    bass.type = 'lowshelf'
    bass.frequency.value = 200
    for (const [param, points] of [[volume.gain, way.volume], [bass.gain, way.bass]] as const) {
      param.setValueAtTime(level(points, at), now)
      for (const [t, v] of points) if (t > at) param.linearRampToValueAtTime(points[0][0] === t ? level(points, t) : v, zero + t)
    }
    source.connect(bass).connect(volume).connect(output)
    source.start(Math.max(now, zero + begins), offset)
    sources.push(source)
  }
  const last = sources.at(-1)
  if (last)
    last.onended = () => {
      silence()
      mixer.playing = false
      mixer.at = 0
    }
}
/** Loudest value of each of `n` slices, 0 to 1. */
export function peaks(buffer: AudioBuffer, n: number): Float32Array {
  const x = buffer.getChannelData(0)
  const out = new Float32Array(n)
  const size = x.length / n
  for (let i = 0; i < n; i++) {
    let top = 0
    for (let k = Math.floor(i * size); k < (i + 1) * size; k += 4) top = Math.max(top, Math.abs(x[k]))
    out[i] = top
  }
  return out
}
