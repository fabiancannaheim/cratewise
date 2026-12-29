<script lang="ts" module>
  export type Stop = { id: number; title: string; artist: string; hard: string[]; at: [number, number] | null }
</script>

<script lang="ts">
  // A set as a flight over the library (D-105): the land is all music the user owns, every stop is a
  // song in the order of the set, and the line shows how far each step goes. Red: a hard step.
  import { untrack } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { currentTime } from '../../lib/player.svelte'
  import { place, project, type Camera } from '../../lib/space/camera'
  import { dim, marks, type Axis } from '../../lib/space/dims.svelte'
  import { NX, NY, shape, type Rgb } from '../../lib/space/gl'
  import { ink, paint } from '../../lib/space/paint'
  import ChartTip from './ChartTip.svelte'
  import Ground, { type Look } from './Ground.svelte'

  /** `part`: not the whole direction, only the piece where the songs are. */
  type Side = Axis & { part?: boolean }
  export type Land = { x: Side; y: Side; cells: [number, number, number, number][] }
  let {
    land,
    stops,
    now,
    bpm,
    playing,
    onplay,
  }: {
    land: Land
    stops: Stop[]
    /** The stop the light is at. */
    now: number | null
    bpm: number | null
    playing: boolean
    onplay: (stop: number) => void
  } = $props()

  const UP = 0.05 // how far above the land the way runs
  let ground = $state() as ReturnType<typeof Ground>
  let hover = $state<number | null>(null)
  const reduced = $derived(prefersReducedMotion.current)

  // ---- the land goes over into another one when the view changes
  let before: Float32Array = new Float32Array(NX * NY * 3)
  let next: Float32Array = new Float32Array(NX * NY * 3)
  let morph = 1
  let first = true
  $effect(() => {
    const l = land
    untrack(() => {
      const mid = next.map((v, i) => before[i] + (v - before[i]) * soft(morph))
      next = shape(l.cells, l.x.steps, l.y.steps)
      before = first ? next : mid
      morph = first || reduced ? 1 : 0
      first = false
      ground.setLand(next, before)
      ground.wake()
    })
  })
  const soft = (t: number) => 1 - (1 - t) ** 3

  // ---- the way: the stops whose place is known, with a bow from each to the next
  type Leg = { from: number; to: number; hard: boolean; line: [number, number, number][] }
  const known = $derived(stops.map((s, i) => ({ ...s, i })).filter((s) => s.at) as (Stop & { i: number; at: [number, number] })[])
  /** Songs at the very same place stand side by side. */
  const spots = $derived.by(() => {
    const taken = new Map<string, number>()
    return new Map(known.map((s) => {
      const key = s.at.map((v) => v.toFixed(2)).join()
      const n = taken.get(key) ?? 0
      taken.set(key, n + 1)
      const a = n * 2.4
      const r = 0.012 * Math.sqrt(n)
      return [s.i, [s.at[0] + r * Math.cos(a), s.at[1] + r * 1.7 * Math.sin(a)] as [number, number]]
    }))
  })
  let legs: Leg[] = []
  function bows(): Leg[] {
    return known.slice(1).map((b, k) => {
      const a = known[k]
      const [p, q] = [spots.get(a.i)!, spots.get(b.i)!]
      const [ha, hb] = [ground.heightAt(...p) + UP, ground.heightAt(...q) + UP]
      const far = Math.hypot(q[0] - p[0], q[1] - p[1])
      const line = Array.from({ length: 25 }, (_, n) => {
        const t = n / 24
        const [u, v] = [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]
        // A bow, and never through a hill.
        return [u, v, Math.max(ha + (hb - ha) * t + Math.sin(t * Math.PI) * far * 0.35, ground.heightAt(u, v) + UP * Math.min(1, t * 6, (1 - t) * 6))] as [number, number, number]
      })
      return { from: a.i, to: b.i, hard: b.hard.length > 0 && b.i === a.i + 1, line }
    })
  }
  $effect(() => {
    void [land, spots]
    legs = bows()
    ground.wake()
  })

  // ---- the light flies to the song that plays
  let light = 0 // which stop, as a number between them
  let draws = 0 // the way is drawn once at the beginning, stop by stop
  function step(dt: number) {
    morph = Math.min(1, morph + dt * 1.6)
    draws = reduced ? 1 : Math.min(1, draws + dt / 2.2)
    const goal = now ?? 0
    const gap = goal - light
    // About a second per step; far away it doesn't stop at every song in between.
    if (reduced || Math.abs(gap) > 3 || Math.abs(gap) < 0.002) light = goal
    else light += Math.sign(gap) * Math.min(Math.abs(gap), dt * Math.max(0.5, Math.abs(gap)) * 1.6)
    return { moves: morph < 1 || draws < 1 || light !== goal || (playing && now !== null && !reduced), scene: { morph: soft(morph), sun: spots.get(goal)?.[0] ?? 0.4 } }
  }
  $effect(() => {
    void [hover, now, playing]
    ground.wake()
  })

  const spot = (c: Camera, i: number) => {
    const [u, v] = spots.get(i)!
    return project(c, place(u, v, ground.heightAt(u, v) + UP))
  }
  function mark(g: CanvasRenderingContext2D, c: Camera, look: Look) {
    axes(g, c, look)
    const bad = paint('var(--bad)')
    const shown = draws * legs.length
    legs.forEach((leg, k) => {
      if (k > shown) return
      const done = now !== null && leg.to <= light + 0.001
      const near = hover !== null && (leg.from === hover || leg.to === hover)
      const color = leg.hard ? bad : look.accent
      const points = leg.line.slice(0, Math.ceil((shown - k) * 25)).map(([u, v, h]) => project(c, place(u, v, h)))
      for (const [w, a] of near || done ? [[7, 0.18], [2.5, 1]] : [[2, now === null ? 0.85 : 0.5]]) {
        g.strokeStyle = ink(color, a)
        g.lineWidth = w
        g.lineCap = 'round'
        g.beginPath()
        points.forEach((q, n) => (n ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])))
        g.stroke()
      }
    })
    // The stops, the farthest first; a number where there is room for it.
    const drawn: [number, number][] = []
    const dots = known.slice(0, Math.floor(shown) + 1).map((s) => ({ s, q: spot(c, s.i) }))
    const important = (i: number) => (i === hover || i === now ? 2 : i === known[0].i || i === known.at(-1)!.i ? 1 : 0)
    for (const { s, q } of [...dots].sort((a, b) => b.q[2] - a.q[2])) {
      g.fillStyle = ink(look.bg)
      g.strokeStyle = ink(s.i === now || s.i === hover ? look.text : look.accent)
      g.lineWidth = 2
      g.beginPath()
      g.arc(q[0], q[1], 4, 0, 7)
      g.fill()
      g.stroke()
    }
    g.font = `600 13px ${look.font}`
    g.textAlign = 'center'
    for (const { s, q } of dots.sort((a, b) => important(b.s.i) - important(a.s.i) || a.s.i - b.s.i)) {
      if (drawn.some(([x, y]) => Math.abs(x - q[0]) < 26 && Math.abs(y - q[1]) < 20)) continue
      drawn.push([q[0], q[1]])
      write(g, look, String(s.i + 1), q[0], q[1] - 16, look.text)
    }
    if (now === null || !known.length) return
    // The light itself, beating in the tempo of the song.
    const at = where(light)
    if (!at) return
    const q = project(c, place(...at))
    const hit = playing && bpm && !reduced ? Math.exp(-(((currentTime() * bpm) / 60) % 1) * 4) : 0.3
    for (const [r, a] of [[20 + hit * 14, 0.14], [11 + hit * 5, 0.3], [6, 1]]) {
      g.fillStyle = ink(look.accent, a)
      g.beginPath()
      g.arc(q[0], q[1], r, 0, 7)
      g.fill()
    }
  }
  /** Where the light is between two stops. */
  function where(x: number): [number, number, number] | null {
    const leg = legs.find((l) => x >= l.from && x <= l.to)
    if (leg) return leg.line[Math.round(((x - leg.from) / (leg.to - leg.from)) * 24)]
    const s = spots.get(Math.round(x))
    return s ? [...s, ground.heightAt(...s) + UP] : null
  }
  function write(g: CanvasRenderingContext2D, look: Look, text: string, x: number, y: number, color: Rgb) {
    g.strokeStyle = ink(look.bg, 0.85)
    g.lineWidth = 4
    g.strokeText(text, x, y)
    g.fillStyle = ink(color)
    g.fillText(text, x, y)
  }
  function axes(g: CanvasRenderingContext2D, c: Camera, look: Look) {
    g.textAlign = 'center'
    for (const [a, across] of [[land.x, true], [land.y, false]] as [Side, boolean][]) {
      if (a.key.startsWith('sound_')) continue
      const p = (t: number, side: number, off: number) => project(c, across ? place(t, side + (side ? off : -off)) : place(side + (side ? off : -off), t))
      const side = p(0.5, 0, 0)[2] <= p(0.5, 1, 0)[2] + 1e-6 ? 0 : 1
      const long = Math.hypot(p(1, side, 0)[0] - p(0, side, 0)[0], p(1, side, 0)[1] - p(0, side, 0)[1])
      if (long < 90) continue
      for (const k of marks(a, long)) {
        const q = p(k.at, side, across ? 0.13 : 0.09)
        write(g, look, a.part && dim(a.key).place ? `towards ${k.text}` : k.text, Math.max(40, Math.min(c.w - 40, q[0])), q[1] + 8, look.muted)
      }
    }
  }

  let shot: Camera | null = null
  function point(uv: [number, number] | null, [x, y]: [number, number]) {
    if (!uv || !shot) return void (hover = null)
    let best = 22 * 22
    let found: number | null = null
    for (const s of known) {
      const q = spot(shot, s.i)
      const d = (q[0] - x) ** 2 + (q[1] - y) ** 2
      if (d < best) [best, found] = [d, s.i]
    }
    hover = found
  }
  const words = $derived(land.x.key.startsWith('sound_') ? 'where alike sounds lie close together' : `${dim(land.x.key).name.toLowerCase()} across and ${dim(land.y.key).name.toLowerCase()} to the back`)
  const HARD: Record<string, string> = { key: 'keys clash', tempo: 'big tempo step' }
</script>

<Ground
  bind:this={ground}
  {step}
  mark={(g, c, look) => ((shot = c), mark(g, c, look))}
  front={0.62}
  onpoint={point}
  onpress={() => hover !== null && onplay(hover)}
  role="img"
  aria-label="The way of the set over your library, {words}. The same songs are in the list below."
>
  {#snippet tip(c, width)}
    {#if hover !== null && stops[hover]?.at}
      {@const s = stops[hover]}
      {@const [x, y] = spot(c, hover)}
      <ChartTip {x} y={Math.max(48, y - 30)} {width}><b>{hover + 1}. {s.title}</b><br />{s.artist}{#if s.hard.length}<br />Step before: {s.hard.map((h) => HARD[h] ?? h).join(', ')}{/if}</ChartTip>
    {/if}
  {/snippet}
</Ground>
