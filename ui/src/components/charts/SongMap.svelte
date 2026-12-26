<script lang="ts">
  // Every track as a dot, in one of two arrangements; switching lets the dots fly over.
  // By tempo: tempo from left to right, energy from bottom to top, colour = key.
  // By sound (M13): tracks that sound alike sit together, colour = the most common genres, and the
  // genres are named where most of their tracks are. A tag like "Electronic" says little, so
  // a finer genre the sound models heard counts first here.
  // Click a dot to play it, drag a box to select. What's playing pulses.
  import { onMount, untrack } from 'svelte'
  import { cubicInOut } from 'svelte/easing'
  import { api } from '../../lib/api'
  import { ui } from '../../lib/ui.svelte'
  import { seriesColor } from '../../lib/genres.svelte'
  import { keyHue, showKey } from '../../lib/keys'
  import { fromList, play, player, type Playing } from '../../lib/player.svelte'
  import Artwork from '../Artwork.svelte'

  export type Dot = Playing & { bpm: number; energy: number; key_camelot: string | null; genre: string | null; sounds_like: string | null; x: number | null; y: number | null }
  export type Area = [number, number, number, number]

  let {
    query,
    by = 'tempo',
    reload = 0,
    bpm = null,
    energy = null,
    area = null,
    range = null,
    heard = $bindable(null),
    onselect,
    onarea,
    onopen,
  }: {
    query: string
    by?: 'tempo' | 'sound'
    reload?: number
    /** Selected tempo and energy (steps 0-9), as set in the filters. */
    bpm?: [number, number] | null
    energy?: [number, number] | null
    /** Selected part of the sound arrangement: left, bottom, right, top (0-1). */
    area?: Area | null
    /** How many dots have a place by sound (null: not known yet). */
    heard?: number | null
    /** Tempo axis, when another chart shares it. */
    range?: [number, number] | null
    onselect: (bpm: [number, number] | null, energy: [number, number] | null) => void
    onarea: (area: Area | null) => void
    onopen: (id: number) => void
  } = $props()

  const LEFT = 32
  const BOTTOM = 22
  const TOP = 8
  const RIGHT = 12
  let width = $state(0)
  let height = $state(0)
  let canvas: HTMLCanvasElement
  let box: HTMLDivElement
  let dots = $state.raw<Dot[]>([])
  let total = $state(0)
  let loaded = $state(false)
  let failed = $state(false)
  let hover = $state<Dot | null>(null)
  let drag = $state<{ x0: number; y0: number; x1: number; y1: number } | null>(null)
  let theme = $state(0)
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  // Tempo and energy are the axes: they don't change which dots exist.
  const rest = $derived.by(() => {
    const p = new URLSearchParams(query)
    for (const k of ['bpm_min', 'bpm_max', 'energy_min', 'energy_max', 'sound_box']) p.delete(k)
    return p.toString()
  })
  $effect(() => {
    const q = rest
    void reload
    api
      .get<{ dots: Dot[]; total: number; kinds: string[] }>(`/api/tracks/map?${q}`)
      .then((r) => {
        if (q !== rest) return
        dots = r.dots
        total = r.total
        kinds = r.kinds
        heard = r.dots.filter((d) => d.x !== null).length
        loaded = true
        failed = false
      })
      .catch(() => (failed = true))
  })

  // The tempo axis covers the bulk of the library; the few beyond sit at the edges.
  const span = $derived.by((): [number, number] => {
    if (range) return range
    if (!dots.length) return [110, 140]
    const s = dots.map((d) => d.bpm).sort((a, b) => a - b)
    const lo = Math.floor(s[Math.floor(s.length * 0.01)] / 5) * 5 - 2
    const hi = Math.ceil(s[Math.floor((s.length - 1) * 0.99)] / 5) * 5 + 2
    return [lo, Math.max(hi, lo + 20)]
  })
  const X = (v: number) => LEFT + ((Math.max(span[0], Math.min(span[1], v)) - span[0]) / (span[1] - span[0])) * (width - LEFT - RIGHT)
  const Y = (v: number) => TOP + (1 - v) * (height - TOP - BOTTOM)
  const bpmAt = (x: number) => span[0] + ((x - LEFT) / (width - LEFT - RIGHT)) * (span[1] - span[0])
  const energyAt = (y: number) => 1 - (y - TOP) / (height - TOP - BOTTOM)
  const step = $derived([1, 2, 5, 10, 20].find((s) => ((span[1] - span[0]) / s) * 44 < width) ?? 20)
  const ticks = $derived.by(() => {
    const out: number[] = []
    for (let v = Math.ceil(span[0] / step) * step; v <= span[1]; v += step) out.push(v)
    return out
  })
  // 0 = by tempo, 1 = by sound; in between while the dots fly.
  let fly = $state(untrack(() => (by === 'sound' ? 1 : 0)))
  $effect(() => {
    const goal = by === 'sound' ? 1 : 0
    const from = untrack(() => fly)
    if (from === goal) return
    if (calm) {
      fly = goal
      return
    }
    const start = performance.now()
    let raf = requestAnimationFrame(function step(now) {
      const p = Math.min(1, (now - start) / 750)
      fly = from + (goal - from) * cubicInOut(p)
      if (p < 1) raf = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(raf)
  })
  const sx = (v: number) => LEFT + v * (width - LEFT - RIGHT)
  const sy = (v: number) => TOP + (1 - v) * (height - TOP - BOTTOM)
  const px = (d: Dot) => (fly === 0 || d.x === null ? X(d.bpm) : X(d.bpm) + (sx(d.x) - X(d.bpm)) * fly)
  const py = (d: Dot) => (fly === 0 || d.y === null ? Y(d.energy) : Y(d.energy) + (sy(d.y) - Y(d.energy)) * fly)
  const there = (d: Dot) => by === 'tempo' || d.x !== null
  const shown = $derived(dots.filter(there))
  const kind = (d: Dot) => d.sounds_like ?? d.genre

  let kinds = $state.raw<string[]>([])
  const slotByName = $derived(new Map(kinds.map((name, i) => [name, i])))
  /** Genre names where most of their tracks sit: the biggest first, none on top of another. */
  const places = $derived.by(() => {
    if (by !== 'sound' || !width) return []
    const groups = new Map<string, Dot[]>()
    for (const d of shown) {
      const k = kind(d)
      if (k) groups.set(k, [...(groups.get(k) ?? []), d])
    }
    const out: { name: string; x: number; y: number; w: number; n: number }[] = []
    const mid = (v: number[]) => v.sort((a, b) => a - b)[Math.floor(v.length / 2)]
    for (const [name, list] of [...groups].sort((a, b) => b[1].length - a[1].length)) {
      if (list.length < Math.max(3, shown.length * 0.01) || out.length === 12) break
      const w = name.length * 7.5 + 32
      const mx = mid(list.map((d) => d.x!))
      const my = mid(list.map((d) => d.y!))
      // In the middle of its tracks; if that's taken, by the nearest of them that's free.
      const spots = [{ x: mx, y: my }, ...list.map((d) => ({ x: d.x!, y: d.y! })).sort((a, b) => Math.hypot(a.x - mx, a.y - my) - Math.hypot(b.x - mx, b.y - my))]
        .slice(0, 1 + list.length / 2)
        .map((s) => ({ x: Math.max(LEFT + w / 2, Math.min(width - RIGHT - w / 2, sx(s.x))), y: Math.max(TOP + 12, sy(s.y) - 22) })) // above the dots, not on them
      const free = spots.find((s) => !out.some((o) => Math.abs(o.x - s.x) < (o.w + w) / 2 && Math.abs(o.y - s.y) < 24))
      if (!free) continue
      const { x, y } = free
      out.push({ name, x, y, w, n: list.length })
    }
    return out
  })
  const inside = (d: Dot) =>
    (!area || (d.x !== null && d.y !== null && d.x >= area[0] && d.x <= area[2] && d.y >= area[1] && d.y <= area[3])) &&
    (!bpm || (Math.round(d.bpm) >= bpm[0] && Math.round(d.bpm) <= bpm[1])) &&
    (!energy || (Math.min(9, Math.floor(d.energy * 10)) >= energy[0] && Math.min(9, Math.floor(d.energy * 10)) <= energy[1]))

  const r = $derived(dots.length > 3000 ? 2.4 : dots.length > 800 ? 3.4 : 5.5)

  function draw(t = 0) {
    if (!width || !height) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = width * dpr
    canvas.height = height * dpr
    const g = canvas.getContext('2d')!
    const css = getComputedStyle(box)
    const v = (n: string) => css.getPropertyValue(n).trim()
    const [la, lb, ch, grid, other, ring] = ['--key-l-a', '--key-l-b', '--key-c', '--grid', '--series-other', '--chart-hot'].map(v)
    g.scale(dpr, dpr)
    g.strokeStyle = grid
    g.globalAlpha = 1 - fly
    g.lineWidth = 1
    g.beginPath()
    for (const x of ticks) (g.moveTo(Math.round(X(x)) + 0.5, TOP), g.lineTo(Math.round(X(x)) + 0.5, height - BOTTOM))
    for (const y of [0, 0.5, 1]) (g.moveTo(LEFT, Math.round(Y(y)) + 0.5), g.lineTo(width - RIGHT, Math.round(Y(y)) + 0.5))
    g.stroke()
    // Dots by colour: a soft glow below, a crisp point above.
    const family = Array.from({ length: 9 }, (_, i) => v(seriesColor(i).slice(4, -1)))
    const colour = (d: Dot) => {
      if (fly > 0.5) {
        const s = slotByName.get(kind(d) ?? '')
        return s === undefined ? other : family[s]
      }
      const h = d.key_camelot ? keyHue(d.key_camelot) : null
      return h === null ? other : `oklch(${d.key_camelot!.endsWith('A') ? la : lb} ${ch} ${h})`
    }
    const front = shown.filter(inside)
    if (front.length < shown.length) {
      g.globalAlpha = 0.16
      for (const d of shown) if (!inside(d)) dot(g, d, r * 0.85, colour(d))
    }
    g.globalAlpha = 1
    const halo = r * 3.8
    // By sound, a dot without a known genre has no light of its own.
    const known = (d: Dot) => fly < 0.5 || slotByName.has(kind(d) ?? '')
    for (const d of front) if (known(d)) g.drawImage(glow(colour(d)), px(d) - halo, py(d) - halo, halo * 2, halo * 2)
    g.globalAlpha = 0.95
    for (const d of front) dot(g, d, known(d) ? r : r * 0.75, colour(d))
    g.globalAlpha = 1
    const now = shown.find((d) => d.id === player.track?.id)
    if (now) {
      const beat = player.playing ? (t / 1000) * (now.bpm / 60) % 1 : 0
      g.strokeStyle = ring
      g.lineWidth = 2
      g.beginPath()
      g.arc(px(now), py(now), r + 4, 0, 7)
      g.stroke()
      if (player.playing) {
        g.globalAlpha = 1 - beat
        g.beginPath()
        g.arc(px(now), py(now), r + 4 + beat * 14, 0, 7)
        g.stroke()
        g.globalAlpha = 1
      }
    }
    if (hover) {
      dot(g, hover, r + 1.5, ring)
      dot(g, hover, r, colour(hover))
    }
  }
  /** A soft light in one colour, drawn once and reused for every dot of that key. */
  const glows = new Map<string, HTMLCanvasElement>()
  function glow(fill: string): HTMLCanvasElement {
    let c = glows.get(fill)
    if (c) return c
    c = document.createElement('canvas')
    c.width = c.height = 64
    const g = c.getContext('2d')!
    // One flat colour, then faded out towards the edge: mixing with "transparent" itself
    // would pass through grey.
    g.fillStyle = fill
    g.fillRect(0, 0, 64, 64)
    const fade = g.createRadialGradient(32, 32, 0, 32, 32, 32)
    fade.addColorStop(0, 'black')
    fade.addColorStop(1, 'transparent')
    g.globalAlpha = ui.light ? 0.14 : 0.36
    g.globalCompositeOperation = 'destination-in'
    g.fillStyle = fade
    g.fillRect(0, 0, 64, 64)
    glows.set(fill, c)
    return c
  }
  function dot(g: CanvasRenderingContext2D, d: Dot, size: number, fill: string) {
    g.fillStyle = fill
    g.beginPath()
    g.arc(px(d), py(d), size, 0, 7)
    g.fill()
  }

  $effect(() => {
    void [shown, fly, slotByName, area, width, height, bpm, energy, hover, player.track?.id, player.playing, theme]
    const onMap = player.playing && dots.length < 3000 && dots.some((d) => d.id === player.track?.id)
    if (!onMap || calm) return draw()
    let raf = requestAnimationFrame(function loop(t) {
      draw(t)
      raf = requestAnimationFrame(loop)
    })
    return () => cancelAnimationFrame(raf)
  })
  onMount(() => {
    const mo = new MutationObserver(() => theme++)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => mo.disconnect()
  })

  function point(e: PointerEvent): [number, number] {
    const b = box.getBoundingClientRect()
    return [e.clientX - b.left, e.clientY - b.top]
  }
  /** The nearest dot counts, so nobody has to hit a 4 px point. */
  function nearest(x: number, y: number): Dot | null {
    let best: Dot | null = null
    let dist = 14 * 14
    for (const d of shown) {
      const q = (px(d) - x) ** 2 + (py(d) - y) ** 2
      if (q < dist && inside(d)) (best = d), (dist = q)
    }
    return best
  }
  function down(e: PointerEvent) {
    if (e.button) return
    const [x, y] = point(e)
    box.setPointerCapture(e.pointerId)
    drag = { x0: x, y0: y, x1: x, y1: y }
  }
  function move(e: PointerEvent) {
    const [x, y] = point(e)
    if (drag) drag = { ...drag, x1: x, y1: y }
    hover = drag && Math.hypot(drag.x1 - drag.x0, drag.y1 - drag.y0) > 5 ? null : nearest(x, y)
  }
  function up() {
    if (!drag) return
    const { x0, y0, x1, y1 } = drag
    drag = null
    if (Math.hypot(x1 - x0, y1 - y0) > 5 && by === 'sound') {
      const at = (x: number) => Math.round(1000 * Math.max(0, Math.min(1, (x - LEFT) / (width - LEFT - RIGHT)))) / 1000
      const up = (y: number) => Math.round(1000 * Math.max(0, Math.min(1, 1 - (y - TOP) / (height - TOP - BOTTOM)))) / 1000
      onarea([at(Math.min(x0, x1)), up(Math.max(y0, y1)), at(Math.max(x0, x1)), up(Math.min(y0, y1))])
    } else if (Math.hypot(x1 - x0, y1 - y0) > 5) {
      const b = [bpmAt(Math.min(x0, x1)), bpmAt(Math.max(x0, x1))].map(Math.round) as [number, number]
      const e = [energyAt(Math.max(y0, y1)), energyAt(Math.min(y0, y1))].map((v) => Math.max(0, Math.min(9, Math.floor(v * 10)))) as [number, number]
      onselect(b, e[0] === 0 && e[1] === 9 ? null : e)
    } else if (hover) play(hover, { list: fromList(shown.filter(inside)) })
    else if (by === 'sound' && area) onarea(null)
    else if (by === 'tempo' && (bpm || energy)) onselect(null, null)
  }
  const sel = $derived.by(() => {
    if (drag) return { x: Math.min(drag.x0, drag.x1), y: Math.min(drag.y0, drag.y1), w: Math.abs(drag.x1 - drag.x0), h: Math.abs(drag.y1 - drag.y0) }
    if (by === 'sound') return area && { x: sx(area[0]), y: sy(area[3]), w: sx(area[2]) - sx(area[0]), h: sy(area[1]) - sy(area[3]) }
    if (!bpm && !energy) return null
    const a = X(bpm ? bpm[0] - 0.5 : span[0])
    const b = X(bpm ? bpm[1] + 0.5 : span[1])
    const t = Y(energy ? Math.min(1, (energy[1] + 1) / 10) : 1)
    return { x: a, y: t, w: b - a, h: Y(energy ? Math.max(0, energy[0] / 10) : 0) - t }
  })
</script>

<!-- The list and the filters reach every track from the keyboard. -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<div
  class={['map', { hit: !!hover }]}
  bind:this={box}
  bind:clientWidth={width}
  bind:clientHeight={height}
  role="img"
  aria-label={by === 'sound' ? `Song map: ${shown.length} tracks, those that sound alike close together, coloured by genre` : `Song map: ${total} tracks by tempo and energy, coloured by key`}
  onpointerdown={down}
  onpointermove={move}
  onpointerup={up}
  onpointerleave={() => (hover = null)}
  onpointercancel={() => (drag = null)}
  ondblclick={() => hover && onopen(hover.id)}
>
  <canvas bind:this={canvas}></canvas>
  {#if by === 'tempo'}
  {#each ticks as t (t)}<span class="tick num" style:left="{X(t)}px" style:bottom="0">{t}</span>{/each}
  {#each [0, 5, 10] as e (e)}<span class="tick y num" style:top="{Y(e / 10)}px">{e}</span>{/each}
  {/if}
  {#each places as p (p.name)}<span class={["place", { quiet: hover && kind(hover) !== p.name }]} style:left="{p.x}px" style:top="{p.y}px" style:opacity={Math.max(0, fly * 2 - 1)}><i style:background={seriesColor(slotByName.get(p.name) ?? 8)}></i>{p.name}</span>{/each}
  {#if sel}<div class="sel" style:left="{sel.x}px" style:top="{sel.y}px" style:width="{sel.w}px" style:height="{sel.h}px"></div>{/if}
  {#if failed}<p class="msg">The song map didn't load. Change a filter to try again.</p>
  {:else if loaded && !dots.length}<p class="msg">No analyzed tracks match these filters.</p>{/if}
  {#if hover}
    {@const left = px(hover) > width - 260}
    <div class={["card float", { left }]} style:left="{px(hover) + (left ? -14 : 14)}px" style:top="{Math.min(height - 66, Math.max(0, py(hover) - 30))}px" aria-hidden="true">
      <Artwork trackId={hover.id} size={44} seed={hover.artist} radius="var(--radius-sm)" />
      <div class="clip">
        <strong class="clip">{hover.title}</strong>
        <span class="clip">{hover.artist ?? 'Unknown artist'}</span>
        {#if by === 'sound' && kind(hover)}<span class="clip">{hover.sounds_like ? 'sounds like ' : ''}{kind(hover)}</span>{/if}
        <span class="num">{hover.bpm} BPM · {showKey(hover.key_camelot)} · energy {(hover.energy * 10).toFixed(1)}</span>
      </div>
    </div>
  {/if}
</div>

<style>
  .map {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 0;
    cursor: crosshair;
    touch-action: none;
    user-select: none;
  }
  .hit {
    cursor: pointer;
  }
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .tick {
    position: absolute;
    transform: translateX(-50%);
    font-size: var(--t-1);
    color: var(--faint);
    pointer-events: none;
  }
  .place {
    position: absolute;
    transform: translate(-50%, -50%);
    padding: 1px var(--s-3);
    border-radius: var(--radius-sm);
    background: color-mix(in oklab, var(--bg) 72%, transparent);
    font-size: var(--t-2);
    font-weight: 600;
    white-space: nowrap;
    pointer-events: none;
    transition: color var(--fast);
  }
  .place i {
    display: inline-block;
    width: 8px;
    height: 8px;
    margin-right: var(--s-2);
    border-radius: 50%;
  }
  .quiet {
    color: var(--faint);
  }
  .y {
    left: 14px;
    transform: translate(-50%, -50%);
  }
  .sel {
    position: absolute;
    border: 1px solid var(--accent);
    background: var(--accent-soft);
    border-radius: var(--radius-sm);
    pointer-events: none;
  }
  .card {
    position: absolute;
    z-index: 5;
    display: flex;
    gap: var(--s-4);
    width: 240px;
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
    inset: 40% 0 auto;
    margin: 0;
    text-align: center;
    color: var(--muted);
  }
</style>
