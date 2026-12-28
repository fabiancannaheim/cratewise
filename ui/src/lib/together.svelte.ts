// Pieces of songs that play as loops on one clock. Switching only changes which one is heard, so
// nothing starts again and the ear can compare.
import { errorText } from './api'
import { pause as pausePlayer, player } from './player.svelte'

export type Source = { track_id: number } | { path: string }
/** `level`: 1 as it is, less to make a loud one as quiet as the others. */
export type Piece = { source: Source; start_s: number; level: number }

export const PIECE_S = 20
/** `from`: a single part is playing, of this song. */
export const ear = $state<{ playing: boolean; loading: boolean; heard: number; from: number | null; error: string | null }>({ playing: false, loading: false, heard: 0, from: null, error: null })

let ctx: AudioContext | null = null
let kept: { key: string; buffers: AudioBuffer[] } | null = null
let levels: number[] = []
let gains: GainNode[] = []
let sources: AudioBufferSourceNode[] = []
let output: GainNode | null = null
let began = 0
let asked = 0

/** The files may have changed: read them again next time. */
export function forget(): void {
  kept = null
}
async function fetched({ source, start_s }: Piece): Promise<AudioBuffer> {
  const q = new URLSearchParams({ start_s: String(start_s), seconds: String(PIECE_S) })
  if ('path' in source) q.set('path', source.path)
  else q.set('track_id', String(source.track_id))
  const resp = await fetch(`/api/reference/clip?${q}`)
  if (!resp.ok) throw new Error((await resp.json().catch(() => null))?.detail ?? resp.statusText)
  return ctx!.decodeAudioData(await resp.arrayBuffer())
}

export function stop(): void {
  asked++
  for (const s of sources) s.stop()
  output?.disconnect()
  sources = []
  gains = []
  output = null
  Object.assign(ear, { playing: false, loading: false, from: null })
}
/** Seconds since the start of the pieces, or null if nothing plays. */
export function elapsed(): number | null {
  return ctx && sources.length ? Math.max(0, ctx.currentTime - began) % (sources[0].buffer?.duration || PIECE_S) : null
}
export function switchTo(which: number): void {
  ear.heard = which
  gains.forEach((g, i) => g.gain.setTargetAtTime(i === which ? levels[i] : 0, ctx!.currentTime, 0.008)) // no click
}
/** All pieces at once, `ear.heard` is the one to hear. `part`: one piece, once, of that song. */
export async function start(pieces: Piece[], part: number | null = null): Promise<void> {
  stop()
  const mine = ++asked
  Object.assign(ear, { loading: part === null, error: null })
  ctx ??= new AudioContext()
  const key = JSON.stringify(pieces)
  let buffers: AudioBuffer[]
  try {
    buffers = kept?.key === key ? kept.buffers : await Promise.all(pieces.map(fetched))
    await ctx.resume()
  } catch (e) {
    if (mine === asked) Object.assign(ear, { loading: false, error: errorText(e) })
    return
  }
  if (mine !== asked) return // stopped, or something else was asked for
  if (part === null) kept = { key, buffers }
  pausePlayer()
  levels = pieces.map((p) => p.level)
  output = ctx.createGain()
  output.gain.value = player.muted ? 0 : player.volume
  output.connect(ctx.destination)
  began = ctx.currentTime + 0.05
  for (const [i, buffer] of buffers.entries()) {
    const source = ctx.createBufferSource()
    const gain = ctx.createGain()
    source.buffer = buffer
    source.loop = part === null
    gain.gain.value = part !== null || i === ear.heard ? levels[i] : 0
    source.connect(gain).connect(output)
    if (part !== null) source.onended = () => sources[0] === source && stop()
    source.start(began)
    sources.push(source)
    gains.push(gain)
  }
  Object.assign(ear, { playing: part === null, loading: false, from: part })
}
