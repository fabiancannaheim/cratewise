// The user's samples (D-099): the list, what is chosen of it, and hearing one without delay.

import { api, errorText, type Job } from './api'
import { count, note } from './format'
import { pause, player } from './player.svelte'

export type Sample = {
  id: number
  name: string
  pack: string
  seconds: number
  loop: number
  bpm: number | null
  note: string | null
  /** Heard, not from the name. */
  tone: string | null
  kick_hz: number | null
  kind: string | null
  kind_from: 'user' | 'name' | 'sound' | null
  x: number | null
  y: number | null
  /** The first sample with exactly this sound, if there are several. */
  twin: number | null
}
export type SampleFolder = { id: number; path: string; samples: number; failed: number }

/** Replaced as a whole: watching thousands of samples one by one would be slow. */
class Whole<T> {
  now: T = $state.raw() as T
  constructor(first: T) {
    this.now = first
  }
}
export const samples = new Whole<{ items: Sample[]; kinds: string[]; loaded: boolean; error: string | null }>({ items: [], kinds: [], loaded: false, error: null })
export const places = $state<{ folders: SampleFolder[]; suggested: string[]; loaded: boolean }>({ folders: [], suggested: [], loaded: false })

export async function loadSamples(): Promise<void> {
  try {
    const [r, f] = await Promise.all([api.get<{ items: Sample[]; kinds: string[] }>('/api/samples'), api.get<{ folders: SampleFolder[]; suggested: string[] }>('/api/samples/folders')])
    samples.now = { ...r, loaded: true, error: null }
    Object.assign(places, f, { loaded: true })
  } catch (e) {
    samples.now = { ...samples.now, error: errorText(e) }
  }
}
export const readSamples = () => api.post<Job>('/api/jobs', { kind: 'samples' })

/** Eight colours for fourteen kinds: what is used alike shares one, the words tell them apart. */
const FAMILY: Record<string, number> = { kick: 1, snare: 2, clap: 2, 'hand drum': 3, wood: 3, percussion: 3, drums: 3, hat: 4, cymbal: 4, shaker: 4, melodic: 5, fx: 6, bass: 7, vocal: 8 }
export const kindColor = (kind: string | null) => (kind ? `var(--series-${FAMILY[kind]})` : 'var(--series-other)')
export const KIND_NAMES: Record<string, string> = {
  kick: 'Kicks', bass: 'Bass', snare: 'Snares', clap: 'Claps', hat: 'Hi-hats', cymbal: 'Cymbals', shaker: 'Shakers', 'hand drum': 'Hand drums', wood: 'Wood',
  percussion: 'Percussion', drums: 'Drums', melodic: 'Melodic', vocal: 'Vocals', fx: 'Effects',
}
const ONE: Record<string, string> = { hat: 'Hi-hat', fx: 'Effect' }
export const kindName = (kind: string | null) => (kind ? (ONE[kind] ?? kind[0].toUpperCase() + kind.slice(1)) : 'Not sure')

export const lengthText = (s: number) => (s < 10 ? `${s.toFixed(s < 1 ? 2 : 1)} s` : `${count(Math.round(s))} s`)
/** Tempo and note, as far as they are known. ≈: measured, not from the name. */
export const tuned = (s: Sample) => [s.bpm ? `${s.bpm} BPM` : '', s.note ?? (s.kick_hz ? `≈ ${note(s.kick_hz)}` : s.tone ? `≈ ${s.tone}` : '')].filter(Boolean).join(' · ')

// ---- hearing

export const heard = $state<{ id: number | null; playing: boolean; error: string | null }>({ id: null, playing: false, error: null })
export const wave = new Whole<{ id: number; peaks: number[] } | null>(null)
const KEEP = 80
const known = new Map<number, Promise<AudioBuffer>>()
let ctx: AudioContext | null = null
let volume: GainNode | null = null
let source: AudioBufferSourceNode | null = null
let since = 0

function fetched(id: number): Promise<AudioBuffer> {
  let one = known.get(id)
  if (!one) {
    one = (async () => {
      const r = await fetch(`/api/samples/${id}/audio`)
      if (!r.ok) throw new Error(((await r.json().catch(() => null)) as { detail?: string } | null)?.detail ?? "This sample can't be played.")
      return ctx!.decodeAudioData(await r.arrayBuffer())
    })()
    one.catch(() => known.delete(id))
  }
  known.delete(id) // the newest at the end
  known.set(id, one)
  if (known.size > KEEP) known.delete(known.keys().next().value!)
  return one
}

export async function hear(id: number): Promise<void> {
  ctx ??= new AudioContext()
  // Before the first click the browser allows no sound: then pointing stays silent.
  if (ctx.state === 'suspended') void ctx.resume()
  hush()
  heard.id = id
  heard.error = null
  try {
    const buffer = await fetched(id)
    if (heard.id !== id) return
    const all = buffer.getChannelData(0)
    const step = Math.max(1, Math.floor(all.length / 160))
    wave.now = { id, peaks: Array.from({ length: Math.min(160, all.length) }, (_, i) => all.subarray(i * step, (i + 1) * step).reduce((m, v) => Math.max(m, Math.abs(v)), 0)) }
    if (ctx.state !== 'running') return
    if (player.playing) pause()
    if (!volume) (volume = ctx.createGain()).connect(ctx.destination)
    volume.gain.value = player.muted ? 0 : player.volume
    const mine = ctx.createBufferSource()
    mine.buffer = buffer
    mine.connect(volume)
    mine.onended = () => source === mine && ((heard.playing = false), (source = null))
    mine.start()
    source = mine
    since = ctx.currentTime
    heard.playing = true
  } catch (e) {
    if (heard.id === id) heard.error = errorText(e)
  }
}
export function hush(): void {
  heard.playing = false
  const old = source
  source = null
  old?.stop()
}
/** 0-1, how far the one that plays is. */
export const heardAt = () => (source?.buffer && ctx ? Math.min(1, (ctx.currentTime - since) / source.buffer.duration) : 0)
