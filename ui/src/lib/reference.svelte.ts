// An own track against references (S3). The choice lives here, so it is still there after a look
// at another page. Songs play as loops on one clock; switching only changes which one is heard.
import { api, errorText } from './api'
import { PARTS, type Part } from './cues.svelte'
import { duration } from './format'
import { pause as pausePlayer, player } from './player.svelte'

export type Source = { track_id: number } | { path: string }
export type Song = { source: Source; title: string; artist: string }
type Range = { name: string; level: number; width: number }
export type Numbers = {
  lufs: number; loudest: number; peak_db: number; range_lu: number; punch: number
  curve: number[]; ranges: Range[]; loudness: [number, number][]; seconds: number; capped: boolean
  excerpt: { start_s: number; lufs: number }
}
export type Beside = { mine: number; low: number; high: number; off: number }
export type Whole = 'lufs' | 'loudest' | 'peak_db' | 'range_lu' | 'punch'
export type Result = {
  mine: Numbers; refs: Numbers[]; whole: Record<Whole, Beside>
  narrow: { from: number; to: number; off: number }[]
  ranges: { name: string; level: Beside; width: Beside }[]; hz: number[]; low: number[]; high: number[]
}

/** `bars`: bass, mids and highs of each bar, 0 to 9. Empty without a clear beat. */
export type Arrangement = { bpm: number | null; bars: number[][]; parts: Part[]; seconds: number; capped: boolean }

export const MOST = 5
export const EXCERPT_S = 20
export const keyOf = (s: Song): string => ('path' in s.source ? `f${s.source.path}` : `t${s.source.track_id}`)

export const studio = $state<{ mine: Song | null; refs: Song[]; result: Result | null; done: number; busy: boolean; error: string | null; folder: string | null; built: { built: Arrangement | null; error: string | null }[] }>({
  mine: null, refs: [], result: null, done: 0, busy: false, error: null, folder: null, built: [],
})

let turn = 0
/** Each song is measured by itself, so the page can say how far it is. */
export async function compare(): Promise<void> {
  const mine = ++turn
  stop()
  buffers = null
  Object.assign(studio, { result: null, error: null, done: 0, busy: false, built: [] })
  if (!studio.mine || !studio.refs.length) return
  studio.busy = true
  const songs = [studio.mine, ...studio.refs].map((s) => $state.snapshot(s.source) as Source)
  try {
    for (const s of songs) {
      await api.post('/api/reference/measure', s)
      if (mine !== turn) return
      studio.done++
    }
    const result = await api.post<Result>('/api/reference/compare', { mine: songs[0], refs: songs.slice(1) })
    if (mine !== turn) return
    studio.result = result
    void build(songs, mine)
  } catch (e) {
    if (mine !== turn) return
    studio.error = errorText(e)
  }
  studio.busy = false
}
/** How they are built comes after the comparison, song by song: nobody has to wait for it. */
async function build(songs: Source[], mine: number): Promise<void> {
  studio.built = songs.map(() => ({ built: null, error: null }))
  for (const [i, s] of songs.entries()) {
    const got = await api.post<Arrangement>('/api/reference/arrangement', s).then((built) => ({ built, error: null }), (e) => ({ built: null, error: errorText(e) }))
    if (mine !== turn) return
    studio.built[i] = got
  }
}
/** To paste into notes: one line per part. */
export function asText(songs: { name: string; built: Arrangement | null }[]): string {
  return songs.flatMap(({ name, built }) => {
    if (!built?.parts.length) return []
    let bar = 1
    const lines = built.parts.map((p) => {
      const line = `  bar ${bar}\t${duration(p.start_ms / 1000)}\t${PARTS[p.kind].name}, ${p.bars} bars${p.bass ? '' : ', no bass'}`
      bar += p.bars
      return line
    })
    return [`${name} (${built.bpm?.toFixed(1)} BPM)`, ...lines, '']
  }).join('\n')
}
export function setMine(s: Song | null): void {
  studio.mine = s
  void compare()
}
export function addRef(s: Song): void {
  if (studio.refs.length >= MOST || studio.refs.some((r) => keyOf(r) === keyOf(s))) return
  studio.refs = [...studio.refs, s]
  void compare()
}
export function dropRef(s: Song): void {
  studio.refs = studio.refs.filter((r) => keyOf(r) !== keyOf(s))
  void compare()
}

// ---------------------------------------------------------------- listening

/** `heard`: 0 is the own track, then the references in their order. */
export const ear = $state<{ playing: boolean; loading: boolean; heard: number; from: number | null; error: string | null }>({ playing: false, loading: false, heard: 0, from: null, error: null })
let ctx: AudioContext | null = null
let buffers: AudioBuffer[] | null = null
let gains: GainNode[] = []
let sources: AudioBufferSourceNode[] = []
let output: GainNode | null = null

/** Everything as quiet as the quietest: turning up could clip. */
export const evenOut = (r: Result): number[] => {
  const all = [r.mine, ...r.refs].map((n) => n.excerpt.lufs)
  return all.map((l) => 10 ** ((Math.min(...all) - l) / 20))
}
async function piece(s: Song, start_s: number): Promise<AudioBuffer> {
  const q = new URLSearchParams({ start_s: String(start_s), seconds: String(EXCERPT_S) })
  if ('path' in s.source) q.set('path', s.source.path)
  else q.set('track_id', String(s.source.track_id))
  const resp = await fetch(`/api/reference/clip?${q}`)
  if (!resp.ok) throw new Error((await resp.json().catch(() => null))?.detail ?? resp.statusText)
  return ctx!.decodeAudioData(await resp.arrayBuffer())
}
export function stop(): void {
  for (const s of sources) s.stop()
  output?.disconnect()
  sources = []
  gains = []
  output = null
  moment++
  Object.assign(ear, { playing: false, loading: false, from: null })
}
export async function hear(which: number): Promise<void> {
  ear.heard = which
  if (ear.loading) return
  if (ear.playing) {
    gains.forEach((g, i) => g.gain.setTargetAtTime(i === which ? levels[i] : 0, ctx!.currentTime, 0.008)) // no click
    return
  }
  const { result, mine, refs } = studio
  if (!result || !mine) return
  stop() // a part may be playing
  const now = turn
  ctx ??= new AudioContext()
  Object.assign(ear, { loading: true, error: null })
  try {
    buffers ??= await Promise.all([mine, ...refs].map((s, i) => piece(s, (i ? result.refs[i - 1] : result.mine).excerpt.start_s)))
    await ctx.resume()
  } catch (e) {
    if (now === turn) Object.assign(ear, { loading: false, error: errorText(e) })
    return
  }
  if (now !== turn) {
    buffers = null
    return
  }
  if (!ear.loading) return // stopped while loading
  pausePlayer()
  levels = evenOut(result)
  output = ctx.createGain()
  output.gain.value = player.muted ? 0 : player.volume
  output.connect(ctx.destination)
  for (const [i, buffer] of buffers.entries()) {
    const source = ctx.createBufferSource()
    const gain = ctx.createGain()
    source.buffer = buffer
    source.loop = true
    gain.gain.value = i === ear.heard ? levels[i] : 0
    source.connect(gain).connect(output)
    source.start(ctx.currentTime + 0.05)
    sources.push(source)
    gains.push(gain)
  }
  Object.assign(ear, { playing: true, loading: false })
}
let levels: number[] = []
/** One song from a moment on, as loud as in the comparison. */
export async function hearFrom(which: number, ms: number): Promise<void> {
  const { result, mine, refs } = studio
  if (!result || !mine) return
  stop()
  const now = turn
  const asked = ++moment
  ctx ??= new AudioContext()
  ear.error = null
  try {
    const buffer = await piece([mine, ...refs][which], ms / 1000)
    await ctx.resume()
    if (now !== turn || asked !== moment) return
    pausePlayer()
    const source = ctx.createBufferSource()
    output = ctx.createGain()
    output.gain.value = (player.muted ? 0 : player.volume) * evenOut(result)[which]
    output.connect(ctx.destination)
    source.buffer = buffer
    source.connect(output)
    source.onended = () => sources[0] === source && stop()
    source.start()
    sources = [source]
    ear.from = which
  } catch (e) {
    if (now === turn && asked === moment) ear.error = errorText(e)
  }
}
let moment = 0

// ------------------------------------------------------------------ in words

export const RANGE: Record<string, { name: string; hz: string }> = {
  sub: { name: 'Sub', hz: '20–60 Hz' },
  bass: { name: 'Bass', hz: '60–150 Hz' },
  low_mids: { name: 'Low mids', hz: '150–500 Hz' },
  mids: { name: 'Mids', hz: '500 Hz–2 kHz' },
  high_mids: { name: 'High mids', hz: '2–6 kHz' },
  highs: { name: 'Highs', hz: '6–16 kHz' },
}
/** To the names on an equaliser: 630 Hz, 1.6 kHz. */
export const pitch = (hz: number): string => (hz >= 1000 ? `${+(hz / 1000).toFixed(1)} kHz` : `${hz} Hz`)
export const num = (n: number): string => n.toFixed(1).replace('-', '−')

/** What lies outside the span of the references, the largest first. Never what is right. */
export function sentences(r: Result): string[] {
  const than = r.refs.length > 1 ? 'any of your references' : 'your reference'
  const more = (b: Beside, up: string, down: string) => (b.off > 0 ? up : down)
  const by = (b: Beside) => num(Math.abs(b.off))
  const out: [weight: number, text: string][] = []
  for (const x of r.ranges) {
    const { name, hz } = RANGE[x.name]
    if (x.level.off) out.push([Math.abs(x.level.off), `${by(x.level)} dB ${more(x.level, 'more', 'less')} ${name.toLowerCase()} (${hz}) than ${than}`])
    if (x.width.off) out.push([Math.abs(x.width.off) / 5, `${more(x.width, 'Wider', 'Narrower')} ${name.toLowerCase()} than ${than}: ${Math.round(x.width.mine)} % of the sound is at the sides`])
  }
  for (const x of r.narrow) out.push([Math.abs(x.off) / 2, `A ${x.off > 0 ? 'bump' : 'dip'} between ${pitch(x.from)} and ${pitch(x.to)}: up to ${num(Math.abs(x.off))} dB ${x.off > 0 ? 'more' : 'less'} than ${than}`])
  const w = r.whole
  if (w.lufs.off) out.push([Math.abs(w.lufs.off), `${by(w.lufs)} dB ${more(w.lufs, 'louder', 'quieter')} than ${than}`])
  if (w.punch.off) out.push([Math.abs(w.punch.off), `Peaks stand out ${by(w.punch)} dB ${more(w.punch, 'more', 'less')} than in ${than}`])
  if (w.range_lu.off) out.push([Math.abs(w.range_lu.off) / 2, `${more(w.range_lu, 'More', 'Less')} difference between quiet and loud parts than ${than}`])
  return out.sort((a, b) => b[0] - a[0]).map(([, text]) => text)
}
