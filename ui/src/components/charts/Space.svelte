<script lang="ts" module>
  let tooSlow = false // found out once, for every picture until the page is loaded again
  export type Playing = { id: number; title: string }
</script>

<script lang="ts">
  // The library as a space to walk around in (D-096). Two dimensions lie on the ground, any two of
  // what songs can be measured by. As a landscape the height is the number of songs; as songs,
  // every song is a light at its place, with a third dimension upwards. Drag over it and that
  // piece comes out. Turn it, or look from above. Drawn in lib/space/gl.ts; marks, readouts and
  // everything to press are ordinary HTML and a flat canvas on top.
  import { Map as MapIcon, Pause, Play, RotateCcw, RotateCw, X } from '@lucide/svelte'
  import { untrack, type Snippet } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { api, errorText, type TrackPage } from '../../lib/api'
  import { seriesColor } from '../../lib/genres.svelte'
  import { keyHue, showKey } from '../../lib/keys'
  import { currentTime, fromList, play, player, type Playing as Song } from '../../lib/player.svelte'
  import { camera, pick, place, project, type Camera } from '../../lib/space/camera'
  import { GROUPS, changes, dim, dims, loadDims, marks, spanOf, spanText, usable, type Axis, type Span } from '../../lib/space/dims.svelte'
  import { always, NX, NY, sample, shape, Stage, type Rect, type Rgb } from '../../lib/space/gl'
  import { toast } from '../../lib/toast.svelte'
  import { ui } from '../../lib/ui.svelte'
  import Artwork from '../Artwork.svelte'
  import Select from '../Select.svelte'
  import ChartTip from './ChartTip.svelte'

  type Dot = Song & { bpm: number | null; energy: number | null; key_camelot: string | null; genre: string | null; sounds_like: string | null; at: (number | null)[]; tone: number | null }
  type Land = { x: Axis; y: Axis; total: number; missing: number; genres: string[]; cells: [number, number, number, number][] }

  let {
    query,
    params,
    reload = 0,
    store,
    height,
    top = 24,
    tint = null,
    onchange = null,
    onopen,
    onsong,
    empty,
  }: {
    /** The Library's filters, as text. What they say about the ground's directions is shown as the piece. */
    query: string
    params: URLSearchParams
    reload?: number
    /** Remembers how the user left it, under this name. */
    store: string
    height: number
    /** Room for what stands over the picture. */
    top?: number
    /** A colour for the whole land, e.g. of the genre it shows. */
    tint?: string | null
    /** The piece is the Library's filter: every change goes there. Without it, the piece stays here. */
    onchange?: ((changes: Record<string, string | null>) => void) | null
    onopen?: (changes: Record<string, string | null>) => void
    onsong?: (id: number) => void
    empty?: Snippet
  } = $props()

  // ---- how it stands
  type View = { x: string; y: string; z: string; c: string; songs: boolean }
  const VIEWS: { name: string; set: Omit<View, 'songs'>; songs?: boolean }[] = [
    { name: 'Tempo and energy', set: { x: 'bpm', y: 'energy', z: 'valence', c: 'key' } },
    { name: 'Mood', set: { x: 'valence', y: 'arousal', z: 'energy', c: 'relaxed' } },
    { name: 'Dance floor', set: { x: 'danceability', y: 'dark', z: 'energy', c: 'energy' } },
    { name: 'Voice and bass', set: { x: 'voice', y: 'bass', z: 'energy', c: 'genre' } },
    { name: 'Groove', set: { x: 'swing', y: 'pumping', z: 'density', c: 'genre' } },
    { name: 'Breaks and drops', set: { x: 'without_bass', y: 'drop_jump', z: 'energy', c: 'energy' } },
    { name: 'Risers and breaks', set: { x: 'riser', y: 'break_level', z: 'loudness_range', c: 'energy' } },
    { name: 'Tuning', set: { x: 'tuning', y: 'pitched', z: 'melodic', c: 'key' } },
    { name: 'Hypnotic or melodic', set: { x: 'change', y: 'melodic', z: 'fast_notes', c: 'key' } },
    { name: 'Through the years', set: { x: 'year', y: 'energy', z: 'bpm', c: 'genre' } },
    { name: 'Sounds alike', set: { x: 'sound_x', y: 'sound_y', z: 'energy', c: 'genre' }, songs: true },
  ]
  const KEEP = untrack(() => `cratewise.space.${store}`)
  const STILL = 'cratewise.overview-still'
  let view = $state<View>({ ...VIEWS[0].set, songs: false, ...(JSON.parse(localStorage.getItem(KEEP) ?? '{}') as Partial<View>) })
  let paused = $state(localStorage.getItem(STILL) === 'yes')
  const reduced = $derived(prefersReducedMotion.current)
  $effect(() => localStorage.setItem(KEEP, JSON.stringify(view)))
  void loadDims()

  const known = $derived(new Set(usable().map((d) => d.key)))
  const heard = $derived(known.has('arousal'))
  const views = $derived(VIEWS.filter((v) => (v.set.x.startsWith('sound_') ? heard : known.has(v.set.x) && known.has(v.set.y))))
  const current = $derived(VIEWS.find((v) => v.set.x === view.x && v.set.y === view.y))
  $effect(() => {
    // What was chosen may be gone (another library, the sound models removed).
    if (dims.loaded && known.size && ![view.x, view.y].every((k) => known.has(k) || (k.startsWith('sound_') && heard))) untrack(() => (view = { ...view, ...VIEWS[0].set }))
  })
  const options = (without: string[]) => usable().filter((d) => !without.includes(d.key)).map((d) => ({ value: d.key, label: d.name, group: GROUPS[d.group] }))
  const mapped = $derived(view.x.startsWith('sound_'))
  const axisOptions = (mine: string, other: string) => (mapped ? [{ value: mine, label: 'Sounds alike' }, ...options([])] : options([other]))
  /** Where songs lie by sound the depth means nothing, so it gets no colours of its own. */
  const cover = $derived(tint ?? (mapped ? 'var(--accent)' : null))
  const toneOptions = $derived([{ value: 'key', label: 'Key' }, { value: 'genre', label: 'Genre' }, ...options([])])
  function axisTo(which: 'x' | 'y', key: string) {
    const other = which === 'x' ? 'y' : 'x'
    const next = { ...view, [which]: key }
    if (mapped) next[other] = key === 'energy' ? 'bpm' : 'energy'
    // Three different directions, always.
    if (next.z === next.x || next.z === next.y) next.z = ['energy', 'bpm', 'year', 'length'].find((k) => k !== next.x && k !== next.y)!
    choose(next)
  }
  function choose(next: View) {
    if (!onchange) own = null
    cursor = null
    view = next
  }

  // ---- the numbers
  let land = $state.raw<Land | null>(null)
  let dots = $state.raw<Dot[]>([])
  let kinds = $state.raw<string[]>([])
  let sampled = $state<number | null>(null)
  let error = $state<string | null>(null)
  let again = $state(0)
  const tone = $derived(['key', 'genre'].includes(view.c) ? '' : view.c)
  $effect(() => {
    const q = `${query ? `${query}&` : ''}x=${view.x}&y=${view.y}`
    void [reload, again]
    let gone = false
    api.get<Land>(`/api/tracks/land?${q}`).then(
      (r) => {
        if (gone) return
        land = r
        error = null
      },
      (e) => !gone && (error = errorText(e)),
    )
    return () => (gone = true)
  })
  $effect(() => {
    if (!view.songs) return
    const z = view.z !== view.x && view.z !== view.y ? view.z : ''
    const q = `${query ? `${query}&` : ''}x=${view.x}&y=${view.y}&z=${z}&c=${tone}`
    void [reload, again]
    let gone = false
    api.get<{ dots: Dot[]; total: number; sampled: boolean; kinds: string[] }>(`/api/tracks/map?${q}`).then(
      (r) => {
        if (gone) return
        dots = r.dots
        kinds = r.kinds
        sampled = r.sampled ? r.total : null
      },
      (e) => !gone && (error = errorText(e)),
    )
    return () => (gone = true)
  })
  const ready = $derived(!!land && land.x.key === view.x && land.y.key === view.y)
  const counts = $derived.by(() => {
    const out = new Map<number, number>()
    for (const [i, j, n] of land?.cells ?? []) out.set(j * 1000 + i, (out.get(j * 1000 + i) ?? 0) + n)
    return out
  })
  type Piece = { x: Span; y: Span }
  function look(p: Piece) {
    let n = 0
    const by = new Map<number, number>()
    for (const [i, j, k, g] of land?.cells ?? []) {
      if (i < p.x[0] || i > p.x[1] || j < p.y[0] || j > p.y[1]) continue
      n += k
      if (g) by.set(g, (by.get(g) ?? 0) + k)
    }
    return { n, genres: [...by].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([g]) => land!.genres[g]) }
  }

  // ---- the piece that is cut out
  let own = $state<Piece | null>(null)
  let drag = $state<{ from: [number, number]; to: [number, number]; moved: boolean } | null>(null)
  let cursor = $state<[number, number] | null>(null)
  let stretch = $state<[number, number] | null>(null) // Shift and the arrows: the other corner
  let hover = $state<[number, number] | null>(null)
  const between = (a: number, b: number): Span => [Math.min(a, b), Math.max(a, b)]
  const piece = $derived.by((): Piece | null => {
    if (!land) return null
    if (drag?.moved) return { x: between(drag.from[0], drag.to[0]), y: between(drag.from[1], drag.to[1]) }
    if (cursor && stretch) return { x: between(cursor[0], stretch[0]), y: between(cursor[1], stretch[1]) }
    if (!onchange) return own
    const [x, y] = [spanOf(params, land.x), spanOf(params, land.y)]
    return x || y ? { x: x ?? [0, land.x.steps - 1], y: y ?? [0, land.y.steps - 1] } : null
  })
  const rect = $derived.by((): Rect | null => {
    if (!piece || !land || !ready) return null
    const [sx, sy] = [land.x.steps, land.y.steps]
    // A direction without a limit goes to the very edge of the ground.
    const lo = (s: Span) => (s[0] <= 0 ? -0.05 : 0)
    const hi = (s: Span, n: number) => (s[1] >= n - 1 ? 0.05 : 0)
    return [piece.x[0] / sx + lo(piece.x), piece.y[0] / sy + lo(piece.y), (piece.x[1] + 1) / sx + hi(piece.x, sx), (piece.y[1] + 1) / sy + hi(piece.y, sy)]
  })
  const whole = (s: Span, a: Axis) => s[0] <= 0 && s[1] >= a.steps - 1
  const found = $derived(piece && land ? look(piece) : null)
  const pieceText = $derived(piece && land ? ([[land.x, piece.x], [land.y, piece.y]] as [Axis, Span][]).filter(([a, s]) => !whole(s, a)).map(([a, s]) => spanText(a, s)).filter(Boolean).join(' · ') || (mapped ? 'Part of the sound map' : 'Everything') : '')
  const filters = (p: Piece | null) => changes(onchange ? params : new URLSearchParams(query), [[land!.x, p && !whole(p.x, land!.x) ? p.x : null], [land!.y, p && !whole(p.y, land!.y) ? p.y : null]])
  function set(p: Piece | null) {
    if (!land) return
    own = p
    onchange?.(filters(p))
  }
  async function listen() {
    if (!piece) return
    const q = new URLSearchParams(query)
    for (const [k, v] of Object.entries(filters(piece))) if (v === null) q.delete(k)
    else q.set(k, v)
    try {
      const got = await api.get<TrackPage>(`/api/tracks?${q}&limit=200&sort=bpm`)
      if (got.items.length) play(got.items[Math.floor(Math.random() * got.items.length)], { list: fromList(got.items) })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  // ---- colours, read from the theme
  let probe: CanvasRenderingContext2D | null = null
  const seenColors = new Map<string, Rgb>()
  /** Any CSS colour as three numbers, 0-1. */
  function paint(color: string): Rgb {
    const name = color.match(/^var\((--[\w-]+)\)$/)?.[1]
    const text = name ? getComputedStyle(document.documentElement).getPropertyValue(name).trim() : color
    const old = seenColors.get(text)
    if (old) return old
    if (!probe) {
      const c = document.createElement('canvas')
      c.width = c.height = 1
      probe = c.getContext('2d', { willReadFrequently: true })!
    }
    probe.fillStyle = text
    probe.fillRect(0, 0, 1, 1)
    const [r, g, b] = probe.getImageData(0, 0, 1, 1).data
    const out: Rgb = [r / 255, g / 255, b / 255]
    seenColors.set(text, out)
    return out
  }
  const ink = (c: Rgb, a = 1) => `rgb(${c.map((v) => Math.round(v * 255)).join(' ')} / ${a})`
  let look3 = { bg: [0, 0, 0] as Rgb, text: [1, 1, 1] as Rgb, muted: [0, 0, 0] as Rgb, accent: [0, 0, 0] as Rgb, ramp: [] as Rgb[], font: '' }
  let tintNow: Rgb = [0, 0, 0]
  const kind = (d: Dot) => d.sounds_like ?? d.genre
  const kindSlot = $derived(new Map(kinds.map((k, i) => [k, i])))
  function color(d: Dot): Rgb {
    if (view.c === 'genre') {
      const s = kindSlot.get(kind(d) ?? '')
      return paint(s === undefined ? 'var(--series-other)' : seriesColor(s))
    }
    if (view.c === 'key') {
      const h = d.key_camelot ? keyHue(d.key_camelot) : null
      if (h === null) return paint('var(--series-other)')
      const css = getComputedStyle(document.documentElement)
      const v = (n: string) => css.getPropertyValue(n).trim()
      return paint(`oklch(${v(d.key_camelot!.endsWith('A') ? '--key-l-a' : '--key-l-b')} ${v('--key-c')} ${h})`)
    }
    if (d.tone === null) return paint('var(--series-other)')
    const x = Math.min(3.999, d.tone * 4)
    const i = Math.floor(x)
    return look3.ramp[i].map((a, k) => a + (look3.ramp[i + 1][k] - a) * (x - i)) as Rgb
  }

  // ---- the stage
  let box: HTMLDivElement
  let base: HTMLCanvasElement
  let over: HTMLCanvasElement
  let width = $state(0)
  let stage: Stage | null = null
  let flatOnly = $state(false) // no 3D on this computer
  let now: Float32Array = new Float32Array(NX * NY * 3)
  let next: Float32Array = new Float32Array(NX * NY * 3)
  let morph = 1
  let born = 0
  let pitch = $state(0.38)
  let yaw = $state(0)
  let turning = { yaw: 0, pitch: 0.38 }
  let flat = untrack(() => (view.songs ? 1 : 0))
  let tinted = 0
  let lift = 0
  let fly = 1
  let paints = new Float32Array(0)
  let from = new Float32Array(0)
  let to = new Float32Array(0)
  let order: number[] = [] // the songs' ids in the buffers
  let moving = { x: 0, y: 0 } // the view leans a little towards the pointer
  let lean = 0
  let shot = $state.raw<Camera | null>(null)
  const FRONT = 0.38
  const ABOVE = Math.PI / 2 - 0.002
  const fromAbove = $derived(pitch > 1.2)

  const eased = (a: number, b: number, rate: number, dt: number) => (reduced ? b : a + (b - a) * (1 - Math.exp(-rate * dt)))

  $effect(() => {
    const l = land
    if (!l) return
    untrack(() => {
      // From wherever the land is just now, even in the middle of a change.
      const mid = new Float32Array(now.length)
      const m = ease(morph)
      for (let i = 0; i < mid.length; i++) mid[i] = now[i] + (next[i] - now[i]) * m
      next = shape(l.cells, l.x.steps, l.y.steps)
      now = born++ ? mid : next
      morph = born > 1 && !reduced ? 0 : 1
      stage?.setLand(now, next)
      stage?.setWalls(rect, now, next)
      wake()
    })
  })
  $effect(() => {
    const r = rect
    untrack(() => {
      stage?.setWalls(r, now, next)
      wake()
    })
  })
  $effect(() => {
    void [dots, view.c, ui.light, kindSlot]
    untrack(paintSongs)
  })
  function paintSongs() {
    if (!look3.ramp.length) return
    const old = new Map<number, number>()
    order.forEach((id, i) => old.set(id, i))
    const m = fly
    const n = dots.length
    const a = new Float32Array(n * 3)
    const b = new Float32Array(n * 3)
    const p = new Float32Array(n * 4)
    dots.forEach((d, i) => {
      b.set([d.at[0]!, d.at[2] ?? 0, d.at[1]!], i * 3)
      const k = old.get(d.id)
      for (let q = 0; q < 3; q++) a[i * 3 + q] = k === undefined ? b[i * 3 + q] : from[k * 3 + q] + (to[k * 3 + q] - from[k * 3 + q]) * m
      p.set([...color(d), ((d.id * 0.61803) % 1) + 0.001], i * 4)
    })
    const moved = a.some((v, i) => Math.abs(v - b[i]) > 1e-4)
    from = a
    to = b
    paints = p
    order = dots.map((d) => d.id)
    fly = moved && !reduced ? 0 : 1
    stage?.setSongs(from, to, paints)
    wake()
  }
  const ease = (t: number) => 1 - (1 - t) ** 3

  // ---- the clock: only while the picture is on the screen
  let seen = false
  let request = 0
  let clock = 0
  let before = 0
  // A slow computer: first fewer points, then it only moves when touched, then a flat map. Some
  // computers name a graphics chip and still take a second per picture, so the first ones are timed.
  let late = 0
  let coarse = false
  let tired = false
  let timed: number[] = []
  function pace(ms: number) {
    late = ms > 80 ? late + (ms > 300 ? 4 : 1) : Math.max(0, late - 1)
    if (late < 12) return
    late = 0
    if (tired) return giveUp()
    if (coarse || devicePixelRatio <= 1) tired = true
    coarse = true
  }
  function time(from: number) {
    if (!stage || timed.length > 4 || always()) return
    stage.finish()
    timed.push(performance.now() - from)
    if (timed.length === 1) return // this one also had to get everything ready
    if (timed.at(-1)! > 400) return giveUp()
    if (timed.length < 5) return
    const usual = Math.min(...timed.slice(1))
    if (usual > 80) giveUp()
    else if (usual > 30) coarse = true
  }
  function giveUp() {
    if (always()) return
    tooSlow = flatOnly = true
    stage?.end()
    stage = null
    turning = { yaw: 0, pitch: ABOVE }
    pitch = ABOVE
    yaw = 0
    wake()
  }
  function frame(at: number) {
    request = 0
    if (!width || !look3.ramp.length) return
    // Thirty pictures a second are enough while nobody touches it.
    const quick = hover || drag || morph < 1 || fly < 1 || clock < 1.6 || Math.abs(turning.yaw - yaw) + Math.abs(turning.pitch - pitch) > 0.002
    if (!quick && at - before < 30) return wake()
    const dt = before ? Math.min(0.1, (at - before) / 1000) : 0.016
    if (before) pace(at - before)
    clock += dt
    before = at
    const began = performance.now()
    const moves = draw(dt)
    if (land && ready) time(began)
    if (moves && seen) wake()
    else before = 0
  }
  const wake = () => void (request ||= requestAnimationFrame(frame))

  /** Returns whether something still moves. */
  function draw(dt: number): boolean {
    const calm = reduced || paused || tired
    morph = Math.min(1, morph + dt * 1.6)
    fly = Math.min(1, fly + dt * 0.9)
    yaw = eased(yaw, turning.yaw, 9, dt)
    pitch = eased(pitch, turning.pitch, 9, dt)
    flat = eased(flat, view.songs ? 1 : 0, 6, dt)
    tinted = eased(tinted, cover ? 1 : 0, 6, dt)
    lean = calm ? 0 : eased(lean, moving.x, 5, dt)
    const out = rect && !drag?.moved && !view.songs && !fromAbove ? 1 : 0
    lift = eased(lift, out, 10, dt)
    const above = Math.max(0, Math.min(1, (pitch - 0.95) / 0.5))
    const c = camera({ yaw: yaw + lean * 0.05 * (1 - above), pitch }, width, height, top, 46)
    shot = c
    const rise = reduced ? 1 : Math.min(1, clock / 1.5)
    const t = calm ? 0 : clock
    const sun = 0.5 + 0.5 * Math.sin(t * 0.21 - 0.6)
    // With tempo as the ground, every tempo sways at its own speed: they drift apart for 14
    // seconds and come together again.
    const tempo = land?.x.key === 'bpm' ? land.x : null
    const span = tempo ? tempo.steps * tempo.step : 60
    if (stage)
      stage.draw({
        camera: c, dpr: coarse ? 1 : Math.min(devicePixelRatio || 1, 2), time: t, light: ui.light,
        bg: look3.bg, text: look3.text, accent: look3.accent, ramp: look3.ramp, tint: tintNow, tinted,
        rise, morph: ease(morph), sun,
        sway: [calm ? 0 : tempo ? 0.055 : 0.02, 14 - Math.abs((t % 28) - 14), tempo ? tempo.lo : 90],
        tempoSpan: span, flat, above, rect, lift, hover: !view.songs && hover && !drag ? hover : null,
        lines: 30, fly, songs: flat, size: dots.length > 3000 ? 9 : dots.length > 800 ? 13 : 20,
      })
    overlay(c, calm)
    return !calm || morph < 1 || fly < 1 || rise < 1 || Math.abs(flat - (view.songs ? 1 : 0)) > 0.002 || Math.abs(lift - out) > 0.002 || Math.abs(turning.yaw - yaw) + Math.abs(turning.pitch - pitch) > 0.001 || Math.abs(tinted - (cover ? 1 : 0)) > 0.004
  }

  const heightAt = (u: number, v: number) => (view.songs || u < -0.06 || u > 1.06 || v < -0.06 || v > 1.06 ? 0 : sample(next, u, v)[0])
  const beat = (seconds: number, bpm: number) => Math.exp(-(((seconds * bpm) / 60) % 1) * 4)

  /** Marks along the ground, what plays, names on the sound map: a flat canvas on top. */
  function overlay(c: Camera, calm: boolean) {
    const dpr = Math.min(devicePixelRatio || 1, 2)
    const [w, h] = [Math.round(width * dpr), Math.round(height * dpr)]
    if (over.width !== w || over.height !== h) [over.width, over.height] = [w, h]
    const g = over.getContext('2d')!
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.clearRect(0, 0, width, height)
    if (!land || !ready) return
    if (!stage) plain(g, c)
    g.font = `13px ${look3.font}`
    g.textBaseline = 'middle'
    // Each direction is written along the edge that is nearer to the eye.
    const edges = (['x', 'y'] as const).map((which) => {
      const p = (t: number, side: number, off = 0) => project(c, which === 'x' ? place(t, side + (side ? off : -off)) : place(side + (side ? off : -off), t))
      const side = p(0.5, 0)[2] <= p(0.5, 1)[2] + 1e-6 ? 0 : 1
      return { which, a: land![which], p: (t: number, off = 0) => p(t, side, off) }
    })
    for (const { a, p } of edges) {
      const [p0, p1] = [p(0), p(1)]
      const long = Math.hypot(p1[0] - p0[0], p1[1] - p0[1])
      if (long < 70) continue
      const [m, o] = [p(0.5, 0.07), p(0.5, 0.2)]
      const n = Math.hypot(o[0] - m[0], o[1] - m[1]) || 1
      const [dx, dy] = [(o[0] - m[0]) / n, (o[1] - m[1]) / n]
      for (const k of marks(a, long)) {
        const q = p(k.at, 0.065)
        g.strokeStyle = ink(look3.muted, 0.6)
        g.lineWidth = 1
        g.beginPath()
        g.moveTo(q[0], q[1])
        g.lineTo(q[0] + dx * 5, q[1] + dy * 5)
        g.stroke()
        g.textAlign = Math.abs(dx) < 0.45 ? (dim(a.key).place ? (k.at < 0.5 === p0[0] < p1[0] ? 'left' : 'right') : 'center') : dx > 0 ? 'left' : 'right'
        g.fillStyle = ink(look3.muted)
        const tw = g.measureText(k.text).width
        const tx = Math.max(g.textAlign === 'right' ? tw + 4 : g.textAlign === 'center' ? tw / 2 + 4 : 4, Math.min(width - (g.textAlign === 'left' ? tw + 4 : g.textAlign === 'center' ? tw / 2 + 4 : 4), q[0] + dx * 11))
        // Thin outline: a hill may stand behind the word.
        g.strokeStyle = ink(look3.bg, 0.8)
        g.lineWidth = 4
        g.lineJoin = 'round'
        g.strokeText(k.text, tx, q[1] + dy * 16)
        g.fillText(k.text, tx, q[1] + dy * 16)
      }
    }
    if (view.songs && !fromAbove) {
      // Upwards: at the corner of the ground that is farthest to the left.
      const corner = [[0, 0], [0, 1], [1, 0], [1, 1]].sort((a, b) => project(c, place(a[0], a[1]))[0] - project(c, place(b[0], b[1]))[0])[0]
      const at = (up: number) => project(c, place(corner[0], corner[1], up * flat))
      const [low, high] = [at(0), at(1)]
      g.strokeStyle = ink(look3.muted, 0.45)
      g.lineWidth = 1
      g.beginPath()
      g.moveTo(low[0], low[1])
      g.lineTo(high[0], high[1])
      g.stroke()
      const d = dim(view.z)
      g.textAlign = 'left'
      g.fillStyle = ink(look3.muted)
      g.fillText(`${d.name}: ${d.high}`, Math.max(4, high[0] - 8), high[1] - 12)
    }
    if (view.songs && view.c === 'genre' && flat > 0.6) names(g, c)
    if (view.songs && hovered) ring(g, c, hovered, look3.text, 0)
    const p = playingAt
    if (!p) return
    const hit = calm || !player.playing || !p.bpm ? 0.35 : beat(currentTime(), p.bpm)
    if (view.songs) return void (p.dot && ring(g, c, p.dot, look3.accent, player.playing && !calm ? hit : 0))
    // A light over its place in the land, beating in its tempo.
    const [u, v] = p.at
    const foot = project(c, place(u, v, heightAt(u, v)))
    const y0 = Math.max(top + 14, foot[1] - 74)
    const ray = g.createLinearGradient(0, y0, 0, foot[1])
    ray.addColorStop(0, ink(look3.accent, 0.95))
    ray.addColorStop(1, ink(look3.accent, 0.25))
    g.strokeStyle = ray
    g.lineWidth = 2
    g.beginPath()
    g.moveTo(foot[0], y0)
    g.lineTo(foot[0], foot[1])
    g.stroke()
    g.strokeStyle = ink(look3.accent, hit * 0.8)
    g.beginPath()
    g.ellipse(foot[0], foot[1], 10 + (1 - hit) * 34, (10 + (1 - hit) * 34) * Math.max(0.3, Math.sin(pitch)), 0, 0, Math.PI * 2)
    g.stroke()
    g.fillStyle = ink(look3.accent)
    g.beginPath()
    g.arc(foot[0], y0, 5 + hit * 4, 0, Math.PI * 2)
    g.fill()
    g.font = `600 13px ${look3.font}`
    const right = foot[0] < width * 0.72
    const name = p.title.length > 34 ? `${p.title.slice(0, 33)}…` : p.title
    const tw = g.measureText(name).width
    g.fillStyle = ink(look3.bg, 0.82)
    g.fillRect(right ? foot[0] + 13 : foot[0] - 21 - tw, y0 - 11, tw + 8, 22)
    g.fillStyle = ink(look3.text)
    g.textAlign = right ? 'left' : 'right'
    g.fillText(name, right ? foot[0] + 17 : foot[0] - 17, y0 + 1)
  }
  function ring(g: CanvasRenderingContext2D, c: Camera, d: Dot, color: Rgb, hit: number) {
    const [x, y] = spot(c, d)
    const foot = project(c, place(d.at[0]!, d.at[1]!))
    g.strokeStyle = ink(color, 0.45)
    g.lineWidth = 1
    g.beginPath()
    g.moveTo(foot[0], foot[1])
    g.lineTo(x, y)
    g.stroke()
    g.strokeStyle = ink(color)
    g.lineWidth = 2
    g.beginPath()
    g.arc(x, y, 9, 0, Math.PI * 2)
    g.stroke()
    if (!hit) return
    g.strokeStyle = ink(color, hit)
    g.beginPath()
    g.arc(x, y, 9 + (1 - hit) * 18, 0, Math.PI * 2)
    g.stroke()
  }
  /** Without 3D: the land as a flat picture, the songs as dots. */
  function plain(g: CanvasRenderingContext2D, c: Camera) {
    const most = Math.max(1, ...counts.values())
    const [sx, sy] = [land!.x.steps, land!.y.steps]
    for (const [at, n] of counts) {
      const [i, j] = [at % 1000, Math.floor(at / 1000)]
      const [a, b] = [project(c, place(i / sx, (j + 1) / sy)), project(c, place((i + 1) / sx, j / sy))]
      const on = !piece || (i >= piece.x[0] && i <= piece.x[1] && j >= piece.y[0] && j <= piece.y[1])
      g.fillStyle = ink(look3.ramp[Math.min(4, Math.floor((j / sy) * 5))], (0.12 + 0.8 * (n / most) ** 0.62) * (on ? 1 : 0.3) * (view.songs ? 0.25 : 1))
      g.fillRect(a[0], a[1], b[0] - a[0] - 1, b[1] - a[1] - 1)
    }
    if (view.songs)
      dots.forEach((d, i) => {
        const [x, y] = spot(c, d)
        g.fillStyle = ink([paints[i * 4], paints[i * 4 + 1], paints[i * 4 + 2]])
        g.beginPath()
        g.arc(x, y, dots.length > 3000 ? 2 : 3.5, 0, 7)
        g.fill()
      })
  }

  // ---- names of the genres where most of their songs are
  const groups = $derived.by(() => {
    const by = new Map<string, Dot[]>()
    if (!view.songs || view.c !== 'genre') return []
    for (const d of dots) {
      const k = kind(d)
      if (k) by.set(k, [...(by.get(k) ?? []), d])
    }
    const mid = (v: number[]) => v.sort((a, b) => a - b)[Math.floor(v.length / 2)]
    return [...by].filter(([, l]) => l.length >= Math.max(3, dots.length * 0.01)).sort((a, b) => b[1].length - a[1].length).slice(0, 9)
      .map(([name, l]) => ({ name, at: [0, 1, 2].map((i) => mid(l.map((d) => d.at[i] ?? 0))) as [number, number, number] }))
  })
  function names(g: CanvasRenderingContext2D, c: Camera) {
    g.font = `600 13px ${look3.font}`
    g.textAlign = 'center'
    const taken: [number, number, number][] = []
    for (const { name, at } of groups) {
      const tw = g.measureText(name).width + 28
      const [px, py] = project(c, place(at[0], at[1], at[2]))
      const x = Math.max(tw / 2 + 4, Math.min(width - tw / 2 - 4, px))
      const free = [-22, -46, 24, 48].map((d) => py + d).find((y) => y > top + 10 && y < height - 40 && !taken.some(([a, b, t]) => Math.abs(a - x) < (t + tw) / 2 && Math.abs(b - y) < 24))
      if (free === undefined) continue
      taken.push([x, free, tw])
      g.fillStyle = ink(look3.bg, 0.74)
      g.beginPath()
      g.roundRect(x - tw / 2, free - 11, tw, 22, 6)
      g.fill()
      const s = kindSlot.get(name)
      g.fillStyle = ink(paint(s === undefined ? 'var(--series-other)' : seriesColor(s)))
      g.beginPath()
      g.arc(x - tw / 2 + 11, free, 4, 0, 7)
      g.fill()
      g.fillStyle = ink(hovered && kind(hovered) !== name ? look3.muted : look3.text)
      g.fillText(name, x + 7, free + 1)
    }
  }

  // ---- the song that plays
  type Where = { title: string; bpm: number | null; at: [number, number]; dot: Dot | null }
  let playingAt = $state.raw<Where | null>(null)
  $effect(() => {
    const t = player.track
    const [x, y] = [view.x, view.y]
    if (!t) return void (playingAt = null)
    const here = dots.find((d) => d.id === t.id)
    if (view.songs && here) return void (playingAt = { title: here.title ?? '', bpm: here.bpm, at: [here.at[0]!, here.at[1]!], dot: here })
    let gone = false
    api.get<{ dots: Dot[] }>(`/api/tracks/map?ids=${t.id}&x=${x}&y=${y}`).then((r) => {
      const d = r.dots[0]
      if (!gone) playingAt = d ? { title: d.title ?? '', bpm: d.bpm, at: [d.at[0]!, d.at[1]!], dot: null } : null
    }, () => {})
    return () => (gone = true)
  })

  $effect(() => {
    void ui.light
    seenColors.clear()
    look3 = {
      bg: paint('var(--bg)'), text: paint('var(--text)'), muted: paint('var(--muted)'), accent: paint('var(--accent)'),
      ramp: [1, 2, 3, 4, 5].map((i) => paint(`var(--energy-${i})`)),
      font: getComputedStyle(box).fontFamily,
    }
    if (cover) tintNow = paint(cover)
    untrack(paintSongs)
    wake()
  })
  $effect(() => {
    stage = tooSlow ? null : Stage.on(base)
    flatOnly = !stage
    if (!stage) turning.pitch = pitch = ABOVE
    stage?.setLand(now, next)
    stage?.setSongs(from, to, paints)
    untrack(() => stage?.setWalls(rect, now, next))
    const lost = (e: Event) => {
      e.preventDefault()
      stage = null
    }
    const back = () => {
      stage = Stage.on(base)
      stage?.setLand(now, next)
      stage?.setSongs(from, to, paints)
      stage?.setWalls(rect, now, next)
      wake()
    }
    base.addEventListener('webglcontextlost', lost)
    base.addEventListener('webglcontextrestored', back)
    const eye = new IntersectionObserver(([e]) => {
      seen = e.isIntersecting
      if (seen) wake()
    })
    eye.observe(box)
    return () => {
      eye.disconnect()
      cancelAnimationFrame(request)
      base.removeEventListener('webglcontextlost', lost)
      base.removeEventListener('webglcontextrestored', back)
      stage?.end()
      stage = null
    }
  })
  $effect(() => {
    void [width, height, hover, hovered, cursor, drag, piece, paused, reduced, view.songs, cover, player.playing, playingAt]
    wake()
  })

  // ---- pointer
  let hovered = $state.raw<Dot | null>(null)
  let turn: { x: number; y: number; yaw: number; pitch: number } | null = null
  const spot = (c: Camera, d: Dot) => project(c, place(d.at[0]!, d.at[1]!, (d.at[2] ?? 0) + 0.004))
  const stepAt = (u: number, v: number): [number, number] => [
    Math.max(0, Math.min(land!.x.steps - 1, Math.floor(u * land!.x.steps))),
    Math.max(0, Math.min(land!.y.steps - 1, Math.floor(v * land!.y.steps))),
  ]
  function under(e: PointerEvent): { px: number; py: number; uv: [number, number] } | null {
    if (!shot || !land || !ready) return null
    const r = box.getBoundingClientRect()
    const [px, py] = [e.clientX - r.left, e.clientY - r.top]
    return { px, py, uv: pick(shot, px, py, heightAt) }
  }
  function down(e: PointerEvent) {
    const at = under(e)
    if (!at) return
    box.setPointerCapture(e.pointerId)
    if (e.button === 2 && !flatOnly) return void (turn = { x: e.clientX, y: e.clientY, ...turning })
    if (e.button) return
    const s = stepAt(...at.uv)
    stretch = null
    drag = { from: s, to: s, moved: false }
    start = [e.clientX, e.clientY]
  }
  let start = [0, 0]
  function move(e: PointerEvent) {
    if (turn) {
      turning = { yaw: turn.yaw + (e.clientX - turn.x) * 0.006, pitch: Math.max(0.12, Math.min(ABOVE, turn.pitch + (e.clientY - turn.y) * 0.005)) }
      return wake()
    }
    const at = under(e)
    if (!at) return
    moving = { x: -(at.px / width - 0.5) * 2, y: 0 }
    if (drag) {
      const moved = drag.moved || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5
      drag = { ...drag, to: stepAt(...at.uv), moved }
      hovered = null
    }
    hover = [Math.max(0, Math.min(1, at.uv[0])), Math.max(0, Math.min(1, at.uv[1]))]
    if (view.songs && !drag?.moved) {
      let best = 16 * 16
      let found: Dot | null = null
      for (const d of dots) {
        const [x, y] = spot(shot!, d)
        const q = (x - at.px) ** 2 + (y - at.py) ** 2
        if (q < best) [best, found] = [q, d]
      }
      hovered = found
    } else hovered = null
  }
  function up() {
    turn = null
    const d = drag
    drag = null
    if (!d || !land) return
    if (d.moved) return set({ x: between(d.from[0], d.to[0]), y: between(d.from[1], d.to[1]) })
    if (view.songs && hovered) return void play(hovered, { list: fromList(dots) })
    if (piece) return set(null)
    if (view.songs) return
    set(around(d.from))
  }
  /** A click means a place and what is close to it. */
  function around([i, j]: [number, number]): Piece {
    const [a, b] = [Math.round(land!.x.steps / 40), Math.round(land!.y.steps / 14)]
    return { x: [Math.max(0, i - a), Math.min(land!.x.steps - 1, i + a)], y: [Math.max(0, j - b), Math.min(land!.y.steps - 1, j + b)] }
  }
  function leave() {
    hover = hovered = null
    moving = { x: 0, y: 0 }
  }

  // ---- keyboard: the arrows walk over the ground, Shift takes a piece, Enter opens it
  function keydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.altKey || e.metaKey || !land || e.target !== box) return
    const by: Record<string, [number, number]> = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }
    if (e.key in by) {
      const s = stretch ?? cursor
      let to: [number, number]
      if (!s) {
        const most = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 0
        to = [most % 1000, Math.floor(most / 1000)]
      } else to = [Math.max(0, Math.min(land.x.steps - 1, s[0] + by[e.key][0])), Math.max(0, Math.min(land.y.steps - 1, s[1] + by[e.key][1]))]
      if (e.shiftKey && cursor) stretch = to
      else {
        cursor = to
        stretch = null
      }
      hover = [(to[0] + 0.5) / land.x.steps, (to[1] + 0.5) / land.y.steps]
    } else if (e.key === 'Enter' && (piece || cursor)) {
      const p = piece ?? around(cursor!)
      stretch = null
      if (onchange || !own || own.x.join() !== p.x.join() || own.y.join() !== p.y.join()) set(p)
      else onopen?.(filters(p))
    } else if (e.key === 'Escape' && (piece || cursor)) {
      if (piece) set(null)
      cursor = stretch = hover = null
    } else return
    e.preventDefault()
    e.stopPropagation()
  }
  function spin(by: number) {
    turning = { yaw: turning.yaw + (by * Math.PI) / 6, pitch: fromAbove ? FRONT : turning.pitch }
    wake()
  }
  function toAbove() {
    turning = fromAbove ? { yaw: 0, pitch: FRONT } : { yaw: 0, pitch: ABOVE }
    wake()
  }
  function toggle() {
    paused = !paused
    localStorage.setItem(STILL, paused ? 'yes' : 'no')
  }

  const songs = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'song' : 'songs'}`
  const tip = $derived.by(() => {
    if (!hover || !shot || !land || !ready || hovered || (view.songs && !drag?.moved && !cursor)) return null
    const s = cursor ?? stepAt(...hover)
    const p = drag?.moved || stretch ? piece! : { x: [s[0], s[0]] as Span, y: [s[1], s[1]] as Span }
    const [x, y] = project(shot, place(hover[0], hover[1], heightAt(...hover)))
    return { x, y: Math.max(top + 40, y - 22), ...look(p), text: [spanText(land.x, p.x), spanText(land.y, p.y)].filter(Boolean).join(' · ') }
  })
  const spoken = $derived.by(() => {
    const what = mapped ? 'Songs that sound alike' : `${dim(view.x).name} and ${dim(view.y).name.toLowerCase()}`
    if (piece && found) return `${what}. ${pieceText}: ${songs(found.n)}`
    if (cursor && tip) return `${what}. ${tip.text}: ${songs(tip.n)}`
    return `${what}. Arrow keys to read, with Shift to take a piece, Enter to choose it`
  })
</script>

<div class="space">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={['view', { hit: !!hovered }]}
    bind:this={box}
    bind:clientWidth={width}
    style:height="{height}px"
    role="group"
    tabindex="0"
    aria-label={spoken}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={() => ((drag = null), (turn = null))}
    onpointerleave={leave}
    ondblclick={() => hovered && onsong?.(hovered.id)}
    oncontextmenu={(e) => e.preventDefault()}
    onkeydown={keydown}
    onblur={() => ((cursor = null), (stretch = null), (hover = null))}
  >
    <canvas bind:this={base} style:visibility={flatOnly ? 'hidden' : null} aria-hidden="true"></canvas>
    <canvas bind:this={over} class="over" aria-hidden="true"></canvas>
    {#if tip}
      <ChartTip x={tip.x} y={tip.y} {width}><b>{songs(tip.n)}</b> · {tip.text}{#if tip.genres.length}<br />{tip.genres.join(', ')}{/if}</ChartTip>
    {/if}
    {#if hovered && shot}
      {@const [x, y] = spot(shot, hovered)}
      {@const left = x > width - 280}
      <div class={['card float', { left }]} style:left="{x + (left ? -16 : 16)}px" style:top="{Math.min(height - 76, Math.max(0, y - 34))}px" aria-hidden="true">
        <Artwork trackId={hovered.id} size={48} seed={hovered.artist} radius="var(--radius-sm)" />
        <div class="clip">
          <strong class="clip">{hovered.title}</strong>
          <span class="clip">{hovered.artist ?? 'Unknown artist'}</span>
          <span class="clip num">{#if hovered.bpm}{hovered.bpm} BPM · {/if}{#if hovered.key_camelot}{showKey(hovered.key_camelot)} · {/if}{kind(hovered) ?? ''}</span>
        </div>
      </div>
    {/if}
    {#if error}<p class="msg">The picture didn’t load. <button onclick={() => again++}>Try again</button></p>
    {:else if ready && land!.total === land!.missing}<div class="msg">{#if empty}{@render empty()}{:else}No song that matches has both values.{/if}</div>{/if}
  </div>

  {#if piece && found && !drag}
    <div class="piece float" role="status" style:top="{top}px">
      <span><b>{songs(found.n)}</b> <span class="muted">{pieceText}</span></span>
      <button class="ghost" disabled={!found.n} onclick={listen}><Play size={16} /> Listen</button>
      {#if onopen && !onchange}<button class="primary" disabled={!found.n} onclick={() => onopen(filters(piece))}>Open in the Library</button>{/if}
      <button class="ghost icon" aria-label="Put the piece back" title="Put the piece back" onclick={() => set(null)}><X size={16} /></button>
    </div>
  {/if}

  <div class="under">
    <div class="seg" role="group" aria-label="Show">
      <button aria-pressed={!view.songs} onclick={() => (view = { ...view, songs: false })}>Landscape</button>
      <button aria-pressed={view.songs} onclick={() => (view = { ...view, songs: true })}>Every song</button>
    </div>
    <div class="views" role="group" aria-label="Views">
      {#each views as v (v.name)}<button class="pill" aria-pressed={current === v} onclick={() => choose({ ...v.set, songs: v.songs ?? view.songs })}>{v.name}</button>{/each}
    </div>
    <div class="axes">
      <span>{mapped ? 'On the ground' : 'Across'}</span><Select label={mapped ? 'On the ground' : 'Across'} filter value={view.x} options={axisOptions('sound_x', view.y)} onchange={(k) => axisTo('x', k)} />
      {#if !mapped}<span>To the back</span><Select label="To the back" filter value={view.y} options={axisOptions('sound_y', view.x)} onchange={(k) => axisTo('y', k)} />{/if}
      {#if view.songs}
        <span>Up</span><Select label="Up" filter value={view.z} options={options([view.x, view.y])} onchange={(k) => (view = { ...view, z: k })} />
        <span>Colour</span><Select label="Colour" filter value={view.c} options={toneOptions} onchange={(k) => (view = { ...view, c: k })} />
      {/if}
    </div>
    <div class="tools">
      {#if !flatOnly}
        <button class="ghost icon" aria-label="Turn left" title="Turn left (or drag with the right mouse button)" onclick={() => spin(1)}><RotateCw size={17} /></button>
        <button class="ghost icon" aria-label="Turn right" title="Turn right (or drag with the right mouse button)" onclick={() => spin(-1)}><RotateCcw size={17} /></button>
        <button class="ghost icon" aria-pressed={fromAbove} aria-label="From above" title="From above" onclick={toAbove}><MapIcon size={17} /></button>
        {#if !reduced}<button class="ghost icon" onclick={toggle} aria-label={paused ? 'Move the picture' : 'Hold the picture still'} title={paused ? 'Move the picture' : 'Hold the picture still'}>{#if paused}<Play size={16} />{:else}<Pause size={16} />{/if}</button>{/if}
      {/if}
    </div>
  </div>
  <p class="how">
    {#if view.songs && tone}<span class="scale">{dim(tone).low}{#each { length: 5 } as _, i (i)}<i style:background="var(--energy-{i + 1})"></i>{/each}{dim(tone).high}</span>{/if}
    {view.songs ? 'Every light is a song: click to play it.' : 'The higher, the more songs.'}
    Drag to cut a piece out{#if !flatOnly}, drag with the right mouse button to turn{/if}.
    {#if [view.x, view.y].some((k) => dim(k).place && !k.startsWith('sound_'))}Both ends are measured by your own library.{/if}
    {#if land && land.missing > 0 && land.missing < land.total}{songs(land.missing)} can’t be shown here, because a value is missing.{/if}
    {#if view.songs && sampled}{dots.length.toLocaleString()} of {songs(sampled)} are drawn.{/if}
  </p>
</div>

<style>
  .space {
    position: relative;
  }
  .view {
    position: relative;
    cursor: crosshair;
    touch-action: pan-y;
    user-select: none;
  }
  .hit {
    cursor: pointer;
  }
  .view:focus-visible {
    outline-offset: -2px;
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
  }
  .over {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .tools {
    display: flex;
    margin-left: auto;
  }
  .under {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4) var(--s-6);
    padding: var(--s-4) var(--s-8) 0;
  }
  .views,
  .axes {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
  }
  .axes span {
    color: var(--muted);
  }
  .axes > :global(.select) {
    margin-right: var(--s-4);
  }
  .pill {
    border-radius: var(--r-full);
    background: none;
    box-shadow: inset 0 0 0 1px var(--border-strong);
    color: var(--muted);
  }
  .pill[aria-pressed='true'] {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 1px var(--accent);
    color: var(--text);
  }
  .how {
    margin: 0;
    padding: var(--s-4) var(--s-8) 0;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .scale {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    margin-right: var(--s-4);
  }
  .scale i {
    width: 14px;
    height: 8px;
  }
  .scale i:first-of-type {
    margin-left: var(--s-2);
  }
  .scale i:last-of-type {
    margin-right: var(--s-2);
  }
  .piece {
    position: absolute;
    z-index: 4;
    left: 50%;
    transform: translateX(-50%);
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) var(--s-3) var(--s-3) var(--s-5);
    white-space: nowrap;
  }
  .card {
    position: absolute;
    z-index: 5;
    display: flex;
    gap: var(--s-4);
    width: 260px;
    padding: var(--s-3);
    pointer-events: none;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .left {
    transform: translateX(-100%);
  }
  .card .clip {
    display: block;
  }
  strong {
    color: var(--text);
    font-size: var(--t-3);
    font-weight: 600;
  }
  .msg {
    position: absolute;
    inset: 42% 0 auto;
    margin: 0;
    text-align: center;
    color: var(--muted);
  }
</style>
