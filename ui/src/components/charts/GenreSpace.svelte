<script lang="ts">
  // The new genre maps to try (PLAN_GENRE_MAGIC 7), beside the bubble map that stays: circles of light, a space to fly
  // through, islands. Every song is one light, once; between two genres it lies between them. Click a genre to go in, a
  // song to hear it, a bridge to hear what lies on it. The list beside the picture does the same for the keyboard.
  import { Pause, Play } from '@lucide/svelte'
  import { onMount, untrack } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { fade } from 'svelte/transition'
  import { api, errorText } from '../../lib/api'
  import { genreChange, type GenreTree } from '../../lib/genres.svelte'
  import { afloat, COVER, Covers, depth } from '../../lib/genrespace/covers'
  import { look as see, onScreen, Painter, type Eye, type Look, type Rgb, type View } from '../../lib/genrespace/gl'
  import { lay, LOOSE, type Ball, type Bridge, type Map3, type Song, type SongRow } from '../../lib/genrespace/layout'
  import { player } from '../../lib/player.svelte'
  import { forget, paint } from '../../lib/space/paint'
  import { Pace } from '../../lib/space/pace'
  import { ui } from '../../lib/ui.svelte'
  import Artwork from '../Artwork.svelte'
  import Loading from '../Loading.svelte'
  import ChartTip from './ChartTip.svelte'

  let { tree, look, layer, given, marks = [], mine = false, focus = null, colour, onfocus, onsongs, onflat }: {
    tree: GenreTree
    /** Where the songs were at another time (D-146). Then nothing is loaded, and none can be moved. */
    given?: SongRow[]
    /** Genres to ring and name, however small. */
    marks?: number[]
    look: Look
    layer: 'shown' | 'public'
    mine?: boolean
    focus?: number | null
    colour: (genre: number) => string
    onfocus: (id: number | null) => void
    /** Play these, the first one now. */
    onsongs: (ids: number[]) => void
    /** This computer can't draw it. */
    onflat: () => void
  } = $props()

  let loaded = $state.raw<Song[] | null>(null)
  const read = (rows: SongRow[]): Song[] => rows.map(([id, genres, shares, own, energy, sx, sy, artist, title, art]) => ({ id, genres, shares, own, energy, sx, sy, artist, title, art }))
  const songs = $derived(given ? read(given) : loaded)
  let error = $state<string | null>(null)
  let W = $state(0)
  let H = $state(0)
  let canvas = $state<HTMLCanvasElement>()
  let sheet = $state<HTMLCanvasElement>()
  let still = $state(false)
  const quiet = $derived(still || prefersReducedMotion.current)
  let tip = $state<{ x: number; y: number; name: string; text: string; song?: Song } | null>(null)
  type Label = { id: number; name: string; songs: number; x: number; y: number; big: number; dim: number }
  let labels = $state.raw<Label[]>([])
  /** The open genre on the screen: what lies around it steps back. */
  let open = $state.raw<{ x: number; y: number; r: number } | null>(null)
  let halos = $state.raw<{ id: number; x: number; y: number; r: number }[]>([])
  let rings = $state.raw<({ x: number; y: number; r: number } | null)[]>([])
  const covers = new Covers(() => (dirty = true))

  async function load() {
    if (given) return
    error = null
    try {
      loaded = read((await api.get<{ songs: SongRow[] }>('/api/genre-space', { layer })).songs)
    } catch (e) {
      error = errorText(e)
    }
  }
  $effect(() => {
    void [layer, tree]
    untrack(load)
  })
  onMount(() => {
    const again = () => void load()
    window.addEventListener('cratewise:values-edited', again)
    return () => window.removeEventListener('cratewise:values-edited', again)
  })

  // ---- what is where
  let was = new Map<number, Ball>()
  const map = $derived<Map3 | null>(songs && lay(tree, songs, look === 'space', given ? was : undefined))
  let painter: Painter | null = null
  let wasAt = new Map<number, [number, number, number]>()
  let morph = { from: -1e9, ms: 1 }
  let left = new Map<number, Ball>() // where each genre comes from
  /** The genres where they are right now, on their way to a new place too: names travel along. */
  function underway(): Map<number, Ball> {
    const k = prefersReducedMotion.current || morph.from < 0 ? 1 : at((performance.now() - morph.from) / morph.ms)
    if (k >= 1) return map!.balls
    const mix = (a: number, b: number) => a + (b - a) * k
    return new Map([...map!.balls].map(([id, b]) => {
      const o = left.get(id) ?? b
      return [id, { ...b, at: [mix(o.at[0], b.at[0]), mix(o.at[1], b.at[1]), mix(o.at[2], b.at[2])], r: mix(o.r, b.r) }]
    }))
  }
  let born = 0
  let dirty = true
  const at = (m: number) => { const x = Math.min(1, Math.max(0, m)); return x * x * (3 - 2 * x) }
  const hueOf = (g: number) => (g === LOOSE ? paint('var(--series-other)') : paint(colour(Math.abs(g))))

  /** Between two genres, a song has something of both colours. */
  function songHue(s: Song): Rgb {
    const c = hueOf(s.genres[0] ?? LOOSE)
    const d = s.genres[1] ? hueOf(s.genres[1]) : c
    const k = s.genres[1] ? s.shares[0] / (s.shares[0] + s.shares[1]) : 1
    return [c[0] * k + d[0] * (1 - k), c[1] * k + d[1] * (1 - k), c[2] * k + d[2] * (1 - k)]
  }
  function upload(m: Map3, list: Song[]) {
    if (!painter) return
    const balls = [...m.balls.values()].filter((b) => b.id >= 0).sort((a, b) => a.depth - b.depth)
    const [a, b, more] = [new Float32Array(balls.length * 4), new Float32Array(balls.length * 4), new Float32Array(balls.length * 4)]
    balls.forEach((x, i) => {
      const o = was.get(x.id) ?? x
      a.set([...o.at, o.r], i * 4)
      b.set([...x.at, x.r], i * 4)
      more.set([x.depth, x.kids.length ? 1 : 0, (x.id * 0.618) % 1, 0], i * 4)
    })
    painter.balls(a, b, ballHues(balls), more)
    painter.ways(ways(m))
    const n = list.length
    const [p, hue, kind] = [new Float32Array(n * 3), new Float32Array(n * 4), new Float32Array(n * 2)]
    list.forEach((s, i) => {
      p.set(wasAt.get(s.id) ?? m.at.subarray(i * 3, i * 3 + 3), i * 3)
      hue.set([...songHue(s), 1], i * 4)
      kind.set([s.energy ?? 0.4, s.own ? 1 : 0], i * 2)
    })
    painter.songs(p, m.at, hue, kind)
  }
  let hot = $state.raw<{ ball?: number; way?: Bridge; song?: number } | null>(null)
  function ballHues(balls: Ball[]) {
    const out = new Float32Array(balls.length * 4)
    balls.forEach((x, i) => out.set([...hueOf(x.id), x.id === hot?.ball || (x.id === focus && taking < 0) ? 1 : 0], i * 4))
    return out
  }
  function ways(m: Map3): Float32Array {
    // A single song between two far genres isn't a way yet.
    const those = m.bridges.filter((w) => w.near || w.songs > 1 || w === hot?.way)
    const out = new Float32Array(those.length * 24)
    those.forEach((w, i) => {
      const [A, B] = [m.balls.get(w.a)!, m.balls.get(w.b)!]
      const [OA, OB] = [was.get(w.a) ?? A, was.get(w.b) ?? B]
      const wide = Math.min(A.r, B.r) * (0.35 + 0.4 * Math.min(1, (w.songs / Math.max(4, Math.min(A.songs, B.songs))) * 3))
      out.set([...OA.at, wide, ...OB.at, wide, ...A.at, wide, ...B.at, wide, ...hueOf(w.a), w.near ? 1 : 0, ...hueOf(w.b), w === hot?.way ? 1 : 0], i * 24)
    })
    return out
  }
  $effect(() => {
    if (!map || !songs || !canvas) return
    void ui.light
    untrack(() => {
      forget()
      if (!painter) {
        painter = Painter.on(canvas!)
        if (!painter || (look === 'islands' && !painter.canHills)) return onflat()
        born = performance.now()
        eye = goal = home(null)
      }
      upload(map!, songs!)
      if (was.size) morph = { from: performance.now(), ms: 1600 }
      left = was
      was = new Map(map!.balls)
      wasAt = new Map(songs!.map((s, i) => [s.id, [map!.at[i * 3], map!.at[i * 3 + 1], map!.at[i * 3 + 2]]]))
      fly(home(focus))
      dirty = true
    })
  })
  $effect(() => {
    void [hot, focus]
    if (!map || !painter) return
    painter.hues(ballHues([...map.balls.values()].filter((b) => b.id >= 0).sort((a, b) => a.depth - b.depth)))
    painter.ways(ways(map))
    dirty = true
  })
  $effect(() => {
    void [mine, marks, W, H, quiet, player.track, player.playing]
    dirty = true
  })

  // ---- the eye
  let eye: Eye = { at: [0, 0, 0], far: 100, yaw: 0, pitch: 0 }
  let goal: Eye = eye
  let flight = { from: eye, start: -1e9, ms: 1 }
  let turned = false
  const SWAY = 0.3
  function home(id: number | null): Eye {
    const b = id !== null ? map?.balls.get(id) : undefined
    const r = b?.r ?? map?.size ?? 10
    const tan = Math.tan((18 * Math.PI) / 180) * Math.min(1, W / Math.max(1, H))
    return { at: b ? [...b.at] : [0, 0, 0], far: (r * (look === 'space' ? (b ? 1.03 : 0.8) : 1.05)) / (look === 'space' ? Math.sin(Math.atan(tan)) : tan), yaw: look === 'space' && turned ? eye.yaw : 0, pitch: look === 'space' ? (turned ? eye.pitch : 0.14) : 0 }
  }
  function fly(to: Eye) {
    goal = to
    flight = { from: { ...eye }, start: performance.now(), ms: prefersReducedMotion.current ? 1 : 900 }
    dirty = true
  }
  let last: number | null = null
  $effect(() => {
    const id = focus
    untrack(() => {
      if (id !== last && map) fly(home(id))
      last = id
    })
  })
  let size = ''
  $effect(() => {
    const now = `${W}x${H}`
    untrack(() => {
      if (map && W && now !== size) eye = goal = home(focus)
      size = now
    })
  })

  let view: View | null = null
  const pace = new Pace()
  $effect(() => {
    if (!canvas) return
    let frame = 0
    let before = 0
    let clock = 0
    const step = (now: number) => {
      frame = requestAnimationFrame(step)
      if (!painter || !map || !W || !H || document.hidden) return
      let moving = now - flight.start < flight.ms || now - morph.from < morph.ms || now - born < 1500
      const live = !quiet && !pace.tired
      if (!dirty && !moving && !(live && now - before > 30)) {
        if (!live) before = 0 // it rests: that is no slow picture
        return
      }
      // Floating is worth less load than flying, so it stops from 50 ms per picture on.
      // Also while the songs only float: close up, with all the covers, that can be the slowest part.
      if ((moving || live) && before && pace.tick((now - before) * (moving ? 1 : 1.6))) return onflat()
      // Slower still: no way there in jerks that only keep the computer busy, but the end of it.
      if (moving && pace.tired && before && now - before > 300) {
        flight.start = Math.min(flight.start, now - flight.ms)
        morph.from = born = -1e9
        moving = false
      }
      if (live) clock += Math.min(60, now - before)
      before = now
      dirty = false
      const t = at((now - flight.start) / flight.ms)
      if (t < 1) {
        const f = flight.from
        const mix = (a: number, b: number) => a + (b - a) * t
        // On the way it goes up a little, so one sees where one flies.
        const lift = Math.sin(t * Math.PI) * 0.12 * Math.max(f.far, goal.far)
        eye = { at: [mix(f.at[0], goal.at[0]), mix(f.at[1], goal.at[1]), mix(f.at[2], goal.at[2])], far: Math.exp(mix(Math.log(f.far), Math.log(goal.far))) + lift, yaw: mix(f.yaw, goal.yaw), pitch: mix(f.pitch, goal.pitch) }
      } else if (flight.start > 0) {
        eye = { ...goal, yaw: eye.yaw === goal.yaw ? goal.yaw : eye.yaw }
        flight.start = -1e9
      }
      if (look === 'space' && live && !turned && t >= 1) eye = goal = { ...eye, yaw: SWAY * Math.sin(clock / 9000) } // a full turn would hide genres behind others
      view = see(eye, W, H)
      // Still too slow: a quarter of the points while it moves, and sharp again where it stops.
      const dpr = pace.tired && moving ? 0.5 : pace.coarse ? 1 : Math.min(2, devicePixelRatio || 1)
      const [w, h] = [Math.round(W * dpr), Math.round(H * dpr)]
      if (canvas!.width !== w || canvas!.height !== h) [canvas!.width, canvas!.height] = [w, h]
      painter.draw({ look, view, dpr, time: clock / 1000, light: ui.light, bg: paint(ui.light ? 'var(--bg)' : 'var(--sky-2)'), ink: paint('var(--muted)'), morph: prefersReducedMotion.current ? 1 : (now - morph.from) / morph.ms >= 1 || morph.from < 0 ? 1 : at((now - morph.from) / morph.ms), rise: prefersReducedMotion.current ? 1 : at((now - born) / 1500), mine: mine ? 1 : 0, wide: Math.max(8.4, map.size * 0.16) }, w, h)
      const ctx = sheet!.getContext('2d')!
      if (sheet!.width !== w || sheet!.height !== h) [sheet!.width, sheet!.height] = [w, h]
      const flying = Math.min(morph.from < 0 ? 1 : (now - morph.from) / morph.ms, (now - born) / 1500)
      covers.draw(ctx, { songs: songs!, at: map.at, view, time: clock / 1000, there: prefersReducedMotion.current ? 1 : Math.max(0, Math.min(1, flying * 5 - 4)), pale: mine, skip: taking, top: hot?.song ?? -1, hue: songHue, dpr })
      name(clock / 1000)
      if (moving) dirty = true
    }
    frame = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(frame)
      painter?.gone()
      painter = null
    }
  })

  // ---- names: the big ones first, none over another
  /** How big a song is on the screen: a light, or close up its cover. */
  const wide = (far: number) => { const r = (COVER * view!.scale) / far; return r > 9 ? r : Math.min(13, r * 0.7) }
  function name(time: number) {
    if (!view || !map) return
    const balls = underway()
    const at = focus === null ? undefined : balls.get(focus)
    const mid = at && onScreen(view, at.at)
    open = at && mid && mid[2] > 0 ? { x: mid[0], y: mid[1], r: (at.r * view.scale) / mid[2] } : null
    const inside = (b: Ball | undefined): boolean => !at || (!!b && (b.id === at.id || inside(balls.get(b.parent))))
    const top = focus === null ? 0 : (balls.get(focus)?.depth ?? 0) + 1
    const taken: [number, number, number, number][] = []
    const out: Label[] = []
    const weight = (o: { b: Ball; p: number[] }) => (o.b.id < 0 ? 0.4 : 1) * o.b.r / o.p[2] / (o.b.depth + 1)
    const all = [...balls.values()].filter((b) => b.depth >= top && b.depth <= top + 2 && inside(b)).map((b) => ({ b, p: onScreen(view!, b.at) })).filter(({ p }) => p[2] > 0)
    const marked = new Set(marks)
    for (const id of marks) {
      const b = balls.get(id)
      if (b && inside(b) && !all.some((o) => o.b.id === id)) all.push({ b, p: onScreen(view, b.at) })
    }
    all.sort((x, y) => +marked.has(y.b.id) - +marked.has(x.b.id) || weight(y) - weight(x))
    halos = marks.map((id) => balls.get(id)).filter((b) => !!b).map((b) => ({ b, p: onScreen(view!, b.at) })).filter(({ p }) => p[2] > 0).map(({ b, p }) => ({ id: b.id, x: p[0], y: p[1], r: (b.r * view!.scale) / p[2] }))
    for (const { b, p } of all) {
      const r = (b.r * view.scale) / p[2]
      if ((r < 24 && !marked.has(b.id)) || out.length > 26) continue
      const big = marked.has(b.id) ? 1 : b.id < 0 ? 0 : b.depth === top ? 2 : b.kids.length ? 1 : 0
      // The songs that lie in a genre and in none below it.
      const title = b.id < 0 ? `Just ${b.name}` : b.name
      const w = title.length * [7.5, 9, 11][big] + 16
      // A genre with others in it is named on its rim, one with songs only above them. Taken? Then a bit further on.
      const spots = b.kids.length ? [-90, -120, -60, 90, -150, -30].map((d) => [p[0] + Math.cos((d * Math.PI) / 180) * r * 0.97, p[1] + Math.sin((d * Math.PI) / 180) * r * 0.97]) : [-1.05, 1.05, 0, -0.5, 0.5].map((k) => [p[0], p[1] + k * r])
      if (w > r * 3 && b.depth > top + 1 && !marked.has(b.id)) continue
      const spot = spots.find(([x, y]) => x >= w / 2 && x <= W - w / 2 && y >= 14 && y <= H - 14 && !taken.some((q) => Math.abs(q[0] - x) < (q[2] + w) / 2 && Math.abs(q[1] - y) < (q[3] + 26) / 2))
      if (!spot) continue
      const [x, y] = spot
      taken.push([x, y, w, 26])
      out.push({ id: b.id, name: title, songs: b.songs, x, y, big, dim: look === 'space' ? Math.min(1, Math.max(0.35, 1.5 - (p[2] / eye.far) * 0.6)) : 1 })
    }
    labels = out
    // A ring around the song that plays, and around the one under the hand.
    const on = [player.track ? songs!.findIndex((s) => s.id === player.track!.id) : -1, taking < 0 ? (hot?.song ?? -1) : -1]
    rings = on.map((i) => (i < 0 ? null : afloat(view!, map!.at, i, time))).map((p) => (p && p[2] > 0 ? { x: p[0], y: p[1], r: wide(p[2]) } : null))
    if (taking >= 0 && held) rings = [...rings, { x: held.x, y: held.y, r: 8 }]
  }

  // ---- the hand
  let held: { x: number; y: number; moved: boolean; pan: boolean; song: number } | null = null
  let taking = $state(-1) // the song that follows the hand
  const spot = (e: PointerEvent | WheelEvent | MouseEvent) => { const r = canvas!.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] as const }
  function under(x: number, y: number, places = false): typeof hot {
    if (!view || !map || !songs) return null
    let [best, near] = [-1, 11]
    for (let i = 0; i < songs.length && !places; i++) {
      const p = onScreen(view, map.at, i * 3)
      const d = Math.hypot(p[0] - x, p[1] - y)
      if (p[2] <= 0) continue
      const size = wide(p[2])
      // Of covers that overlap, the one in front.
      const [reach, rank] = size > 9 ? [size, depth(p[2]) / 1e9] : [Math.min(11, size + 5), d]
      if (size > 1.6 && d < reach && rank <= near) [best, near] = [i, rank]
    }
    if (best >= 0) return { song: best }
    let ball: Ball | undefined
    for (const b of map.balls.values()) {
      if (b.id < 0) continue
      const p = onScreen(view, b.at)
      if (p[2] > 0 && Math.hypot(p[0] - x, p[1] - y) < (b.r * view.scale) / p[2] && (!ball || b.depth > ball.depth || (b.depth === ball.depth && p[2] < onScreen(view, ball.at)[2]))) ball = b
    }
    for (const w of map.bridges) {
      if (!w.near) continue
      const [a, b] = [onScreen(view, map.balls.get(w.a)!.at), onScreen(view, map.balls.get(w.b)!.at)]
      const [A, B] = [map.balls.get(w.a)!, map.balls.get(w.b)!]
      const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
      const d = Math.hypot(b[0] - a[0], b[1] - a[1])
      const [ra, rb] = [(A.r * view.scale) / a[2], (B.r * view.scale) / b[2]]
      const t = ((ra + (d - rb)) / 2 / d)
      m[0] = a[0] + (b[0] - a[0]) * t
      m[1] = a[1] + (b[1] - a[1]) * t
      if (Math.hypot(m[0] - x, m[1] - y) < Math.min(ra, rb) * (places ? 0.45 : 0.3)) return { way: w }
    }
    return ball ? { ball: ball.id } : null
  }
  const nameOf = (g: number) => map?.balls.get(g)?.name ?? tree.nodes.find((n) => n.id === g)?.name ?? ''
  const shareWords = (s: Song) => {
    if (!s.genres.length) return 'No genre'
    if (s.genres.length === 1) return nameOf(s.genres[0])
    if (s.genres.length > 2 || Math.abs(s.shares[0] - s.shares[1]) < 0.1) return s.genres.map(nameOf).join(' and ')
    const k = s.shares[0]
    return `${k > 0.75 ? 'Mostly' : 'More'} ${nameOf(s.genres[0])}, ${k > 0.75 ? 'a touch of' : 'some'} ${nameOf(s.genres[1])}`
  }
  const count = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'song' : 'songs'}`
  function move(e: PointerEvent) {
    const [x, y] = spot(e)
    if (held) {
      const [dx, dy] = [x - held.x, y - held.y]
      if (!held.moved && Math.hypot(dx, dy) < 4) return
      held.moved = true
      tip = null
      if (held.song >= 0 && layer === 'shown' && !given && view) {
        taking = held.song
        const p = onScreen(view, map!.at, taking * 3)
        const k = p[2] / view.scale
        painter?.put(taking, [0, 1, 2].map((i) => map!.at[taking * 3 + i] + view!.right[i] * (x - p[0]) * k + view!.up[i] * (p[1] - y) * k))
        hot = under(x, y, true)
        const to = place(x, y)
        tip = { x, y: y - 18, name: songs![taking].title, text: to ? `Move to: ${placeWords(to)}` : 'Let go over a genre' }
        dirty = true
        return
      }
      ;[held.x, held.y] = [x, y]
      if (look === 'space' && !held.pan) {
        turned = true
        eye = goal = { ...eye, yaw: eye.yaw - dx * 0.006, pitch: Math.max(-1.45, Math.min(1.45, eye.pitch + dy * 0.006)) }
      } else if (view) {
        const k = eye.far / view.scale
        eye = goal = { ...eye, at: eye.at.map((v, i) => v - (view!.right[i] * dx - view!.up[i] * dy) * k) as [number, number, number] }
      }
      flight.start = -1e9
      dirty = true
      return
    }
    hot = under(x, y)
    if (hot?.song !== undefined) {
      const s = songs![hot.song]
      tip = { x, y: y - 14, name: s.title, text: `${s.artist || 'Unknown artist'} · ${shareWords(s)}`, song: s }
    } else if (hot?.way) tip = { x, y: y - 14, name: count(hot.way.songs), text: `between ${nameOf(hot.way.a)} and ${nameOf(hot.way.b)}` }
    else if (hot?.ball !== undefined && hot.ball !== focus) tip = { x, y: y - 14, name: nameOf(hot.ball), text: count(map!.balls.get(hot.ball)!.songs) }
    else tip = null
  }
  type To = { genres: number[]; share: number }
  /** What letting go here would mean. */
  function place(x: number, y: number): To | null {
    if (hot?.way && view && map) {
      const w = hot.way
      const [A, B] = [map.balls.get(w.a)!, map.balls.get(w.b)!]
      const [a, b] = [onScreen(view, A.at), onScreen(view, B.at)]
      const [dx, dy] = [b[0] - a[0], b[1] - a[1]]
      const d = Math.hypot(dx, dy)
      const [ra, rb] = [(A.r * view.scale) / a[2], (B.r * view.scale) / b[2]]
      const along = ((x - a[0]) * dx + (y - a[1]) * dy) / d - (ra + d - rb) / 2
      const reach = Math.max(ra + rb - d, Math.min(ra, rb) * 0.3)
      return { genres: [Math.abs(w.a), Math.abs(w.b)], share: Math.max(0.1, Math.min(0.9, 0.5 - along / reach)) }
    }
    return hot?.ball ? { genres: [Math.abs(hot.ball)], share: 1 } : null
  }
  const placeWords = (t: To) => (t.genres.length === 1 ? nameOf(t.genres[0]) : shareWords({ ...songs![0], genres: t.share >= 0.5 ? t.genres : [t.genres[1], t.genres[0]], shares: t.share >= 0.5 ? [t.share, 1 - t.share] : [1 - t.share, t.share] }))
  function back() {
    if (taking >= 0 && map) painter?.put(taking, map.at.subarray(taking * 3, taking * 3 + 3))
    taking = -1
    held = hot = tip = null
    dirty = true
  }
  async function letGo(x: number, y: number) {
    const [i, to] = [taking, place(x, y)]
    const s = songs![i]
    tip = null
    if (!to || (to.genres.length === 1 && s.genres.length === 1 && s.genres[0] === to.genres[0])) return back()
    // It flies on from where it was let go.
    const p = onScreen(view!, map!.at, i * 3)
    const k = p[2] / view!.scale
    wasAt.set(s.id, [0, 1, 2].map((j) => map!.at[i * 3 + j] + view!.right[j] * (x - p[0]) * k + view!.up[j] * (p[1] - y) * k) as [number, number, number])
    held = hot = null
    const ok = await genreChange(
      () => api.put<{ step: number }>('/api/genre-space', { track_id: s.id, genres: to.genres, ...(to.genres.length === 2 ? { share: to.share } : {}) }),
      `“${s.title}”: ${placeWords(to)}.`,
    )
    if (ok) taking = -1
    else back()
  }
  function up(e: PointerEvent) {
    if (taking >= 0) return void letGo(...spot(e))
    const h = held
    held = null
    if (!h || h.moved || !map || !songs) return
    const t = under(...spot(e))
    if (t?.song !== undefined) onsongs([songs[t.song].id])
    else if (t?.way) {
      const w = t.way
      const those = songs.filter((s) => s.genres.length > 1 && [s.genres[0], s.genres[1]].every((g) => g === Math.abs(w.a) || g === Math.abs(w.b)))
      onsongs(those.map((s) => s.id))
    } else if (t?.ball !== undefined) onfocus(t.ball === focus ? null : t.ball)
    else onfocus(null)
  }
  function wheel(e: WheelEvent) {
    e.preventDefault()
    if (!view || !map) return
    const [x, y] = spot(e)
    const k = Math.exp(Math.max(-0.4, Math.min(0.4, e.deltaY * 0.0016)))
    const far = Math.max(2.5, Math.min(map.size * 7, eye.far * k))
    // What is under the pointer stays there.
    const by = ((eye.far - far) / view.scale) as number
    const [dx, dy] = [(x - W / 2) * by, (H / 2 - y) * by]
    eye = goal = { ...eye, far, at: eye.at.map((v, i) => v + view!.right[i] * dx + view!.up[i] * dy) as [number, number, number] }
    flight.start = -1e9
    turned = true
    dirty = true
  }
  $effect(() => {
    const c = canvas
    c?.addEventListener('wheel', wheel, { passive: false })
    return () => c?.removeEventListener('wheel', wheel)
  })
</script>

<div class="look" bind:clientWidth={W} bind:clientHeight={H}>
  {#if error}<Loading {error} onretry={load} />{:else}
    <canvas bind:this={canvas} class={{ hand: hot && (hot.song !== undefined || hot.way || hot.ball !== focus) }}
      role="img" aria-label="Map of your genres: {map ? `${map.bridges.length} pairs of genres share songs` : 'loading'}. The list beside it leads into every genre."
      onpointerdown={(e) => { canvas!.setPointerCapture(e.pointerId); const [x, y] = spot(e); held = { x, y, moved: false, pan: e.shiftKey || e.button === 2, song: e.button === 0 && !e.shiftKey ? (under(x, y)?.song ?? -1) : -1 } }}
      onpointermove={move} onpointerup={up} onpointercancel={back} onpointerleave={() => { if (!held) hot = tip = null }} oncontextmenu={(e) => e.preventDefault()}></canvas>
    <canvas class="sheet" bind:this={sheet} aria-hidden="true"></canvas>
    <div class="names" aria-hidden="true">
      {#if open}<i class="open" transition:fade={{ duration: prefersReducedMotion.current ? 0 : 200 }} style:mask-image="radial-gradient(circle at {open.x}px {open.y}px, transparent {open.r}px, black {open.r + 1}px)"></i>{/if}
      {#each halos as h (h.id)}<i class="halo" style:transform="translate({h.x}px, {h.y}px) translate(-50%, -50%)" style:width="{h.r * 2 + 6}px" style:height="{h.r * 2 + 6}px"></i>{/each}
      {#each labels as l (l.id)}<span class={['n', `b${l.big}`, marks.includes(l.id) && 'marked']} style:transform="translate({l.x}px, {l.y}px) translate(-50%, -50%)" style:opacity={l.dim}>{l.name}</span>{/each}
      {#each rings as r, i (i)}{#if r}<i class={{ ring: true, on: i === 0 }} style:transform="translate({r.x}px, {r.y}px) translate(-50%, -50%)" style:width="{r.r * 2 + 6}px" style:height="{r.r * 2 + 6}px"></i>{/if}{/each}
    </div>
    {#if tip}<ChartTip x={tip.x} y={tip.y} width={W}>{#if tip.song}<span class="with"><Artwork trackId={tip.song.art ? tip.song.id : null} seed={tip.song.artist} size={56} /><span><b>{tip.name}</b><br />{tip.text}</span></span>{:else}<b>{tip.name}</b> {tip.text}{/if}</ChartTip>{/if}
    <button class="icon still" aria-label={still ? 'Let it move' : 'Hold it still'} title={still ? 'Let it move' : 'Hold it still'} onclick={() => (still = !still)}>{#if still}<Play size={16} />{:else}<Pause size={16} />{/if}</button>
  {/if}
</div>

<style>
  .look {
    position: relative;
    width: 100%;
    height: 100%;
    overflow: hidden;
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
    cursor: grab;
    touch-action: none;
  }
  canvas.hand {
    cursor: pointer;
  }
  .sheet {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .with {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .names {
    position: absolute;
    inset: 0;
    pointer-events: none;
    overflow: hidden;
  }
  .n {
    position: absolute;
    left: 0;
    top: 0;
    white-space: nowrap;
    font-size: var(--t-2);
    font-weight: 600;
    color: var(--text);
    text-shadow:
      0 0 3px var(--bg),
      0 0 8px var(--bg),
      0 0 14px var(--bg);
  }
  .open {
    position: absolute;
    inset: 0;
    background: color-mix(in srgb, var(--bg) 72%, transparent);
  }
  .halo {
    position: absolute;
    left: 0;
    top: 0;
    border: 2px solid var(--accent);
    border-radius: var(--r-full);
  }
  .marked {
    padding: 0 var(--s-3);
    border-radius: var(--radius-sm);
    background: var(--bg);
  }
  .ring {
    position: absolute;
    left: 0;
    top: 0;
    border: 2px solid var(--text);
    border-radius: var(--r-full);
  }
  .ring.on {
    border-color: var(--accent);
  }
  .b1 {
    font-size: var(--t-3);
  }
  .b2 {
    font-size: var(--t-4);
    font-weight: 700;
  }
  .still {
    position: absolute;
    right: var(--s-4);
    bottom: var(--s-4);
  }
</style>
