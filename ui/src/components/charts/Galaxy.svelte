<script lang="ts">
  // Every sample a star, alike sounds close together (D-099). Point at one to hear it. The wheel
  // or two fingers go nearer, dragging moves. A flat canvas; the list beside it is the same for
  // the keyboard and for screen readers.
  import { Maximize, Minus, Plus } from '@lucide/svelte'
  import { untrack } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { heard, heardAt, kindColor, kindName, KIND_NAMES, lengthText, tuned, type Sample } from '../../lib/samples.svelte'
  import ChartTip from './ChartTip.svelte'

  let {
    items,
    shown,
    chosen,
    near = [],
    onpoint,
    onchoose,
  }: {
    items: Sample[]
    /** The ones that shine; the others stay as a hint. null: all. */
    shown: Set<number> | null
    chosen: number | null
    /** Joined with the chosen one by lines, the closest first. */
    near?: number[]
    onpoint: (s: Sample) => void
    onchoose: (s: Sample) => void
  } = $props()

  const EDGE = 40
  const MOST = 24
  const BUILD_MS = 900
  let w = $state(0)
  let h = $state(0)
  let canvas: HTMLCanvasElement
  let zoom = $state(1)
  let middle = $state<[number, number]>([0.5, 0.5])
  let over = $state<Sample | null>(null)
  let dragging = $state(false)
  const still = $derived(prefersReducedMotion.current)

  const stars = $derived(items.filter((s) => s.x !== null))
  const byId = $derived(new Map(stars.map((s) => [s.id, s])))
  const px = (x: number) => w / 2 + (x - middle[0]) * (w - 2 * EDGE) * zoom
  const py = (y: number) => h / 2 + (y - middle[1]) * (h - 2 * EDGE) * zoom

  // ---- names where a kind is densest
  const names = $derived.by(() => {
    const [NX, NY] = [22, 14]
    const kinds = new Map<string, Map<number, Sample[]>>()
    for (const s of stars) {
      if (!s.kind || (shown && !shown.has(s.id))) continue
      let cells = kinds.get(s.kind)
      if (!cells) kinds.set(s.kind, (cells = new Map()))
      const cell = Math.min(NY - 1, Math.floor(s.y! * NY)) * NX + Math.min(NX - 1, Math.floor(s.x! * NX))
      cells.set(cell, [...(cells.get(cell) ?? []), s])
    }
    return [...kinds].flatMap(([kind, cells]) => {
      const n = [...cells.values()].reduce((a, c) => a + c.length, 0)
      if (n < 5) return []
      const best = [...cells.values()].reduce((a, c) => (c.length > a.length ? c : a))
      const mean = (f: (s: Sample) => number) => best.reduce((a, s) => a + f(s), 0) / best.length
      return [{ kind, n, x: mean((s) => s.x!), y: mean((s) => s.y!) }]
    }).sort((a, b) => b.n - a.n)
  })
  const labels = $derived.by(() => {
    const out: { kind: string; left: number; top: number }[] = []
    for (const l of names) {
      const [left, top] = [px(l.x), py(l.y)]
      const half = KIND_NAMES[l.kind].length * 5 + 10
      if (left < half || left > w - half || top < 16 || top > h - 16) continue
      if (out.every((o) => Math.abs(o.top - top) > 26 || Math.abs(o.left - left) > half + KIND_NAMES[o.kind].length * 5 + 10)) out.push({ kind: l.kind, left, top })
    }
    return out
  })

  // ---- painting
  const ink = (name: string) => getComputedStyle(canvas).getPropertyValue(name).trim()
  const color = (kind: string | null) => ink(kindColor(kind).slice(4, -1))
  const sprites = new Map<string, HTMLCanvasElement>()
  /** A soft round light: `core` is how much of it is solid. */
  function light(paint: string, core: number): HTMLCanvasElement {
    const key = paint + core
    let c = sprites.get(key)
    if (!c) {
      c = document.createElement('canvas')
      c.width = c.height = 64
      const g = c.getContext('2d')!
      const r = g.createRadialGradient(32, 32, 0, 32, 32, 32)
      const from = core ? core + 0.06 : 0
      if (core) for (const at of [0, core]) r.addColorStop(at, `color-mix(in srgb, ${paint} ${at ? 82 : 45}%, white)`)
      // Fades out like a real light, without an edge that could be seen.
      for (let i = 0; i <= 8; i++) r.addColorStop(from + ((1 - from) * i) / 8, `color-mix(in srgb, ${paint} ${(core ? 58 : 100) * (Math.exp(-4 * (i / 8) ** 2) - Math.exp(-4)) * (1 - i / 8)}%, transparent)`)
      g.fillStyle = r
      g.fillRect(0, 0, 64, 64)
      sprites.set(key, c)
    }
    return c
  }
  // The clouds behind the stars: painted once, then only stretched.
  const [CW, CH, OUT] = [640, 400, 0.15]
  const clouds = $derived.by(() => {
    void [w > 0, shown]
    if (!canvas || !w) return null
    const c = document.createElement('canvas')
    c.width = CW
    c.height = CH
    const g = c.getContext('2d')!
    // Not added up: where a thousand stars crowd, their colour stays their colour.
    const lit = shown ? stars.filter((s) => shown.has(s.id)) : stars
    const size = 130
    g.globalAlpha = Math.max(0.03, Math.min(0.2, 1.6 / Math.sqrt(lit.length + 1)))
    for (const s of lit) g.drawImage(light(color(s.kind), 0), ((s.x! + OUT) / (1 + 2 * OUT)) * CW - size / 2, ((s.y! + OUT) / (1 + 2 * OUT)) * CH - size / 2, size, size)
    return c
  })

  let born = 0
  let frame = 0
  function draw(now: number) {
    frame = 0
    const g = canvas?.getContext('2d')
    if (!g || !w || !h) return
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr)
      canvas.height = Math.round(h * dpr)
    }
    born ||= now
    const t = still ? 1 : Math.min(1, (now - born) / BUILD_MS)
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.globalAlpha = 1
    g.globalCompositeOperation = 'source-over'
    g.fillStyle = ink('--picture')
    g.fillRect(0, 0, w, h)
    if (clouds) {
      g.globalAlpha = (t * 0.42) / (0.7 + 0.3 * zoom)
      g.drawImage(clouds, px(-OUT), py(-OUT), px(1 + OUT) - px(-OUT), py(1 + OUT) - py(-OUT))
    }
    const me = chosen === null ? undefined : byId.get(chosen)
    const line = ink('--picture-text')
    if (me && near.length) {
      g.lineWidth = 1
      g.strokeStyle = line
      near.slice(0, 12).forEach((id, i) => {
        const o = byId.get(id)
        if (!o) return
        g.globalAlpha = 0.6 - i * 0.04
        g.beginPath()
        g.moveTo(px(me.x!), py(me.y!))
        g.lineTo(px(o.x!), py(o.y!))
        g.stroke()
      })
    }
    const size = Math.min(2.2, 0.75 + 0.25 * zoom) * Math.max(0.7, Math.min(1.5, 1.7 - Math.log10(stars.length + 1) * 0.27))
    for (const dim of [true, false]) {
      for (const s of stars) {
        if (dim !== (shown !== null && !shown.has(s.id))) continue
        // They come out of the middle, one after the other, turning a little.
        const own = Math.max(0, Math.min(1, t * 1.6 - ((s.id * 0.618) % 1) * 0.6))
        const go = 1 - (1 - own) ** 3
        const [dx, dy, a] = [px(s.x!) - w / 2, py(s.y!) - h / 2, (1 - go) * 1.1]
        const x = w / 2 + (dx * Math.cos(a) - dy * Math.sin(a)) * go
        const y = h / 2 + (dx * Math.sin(a) + dy * Math.cos(a)) * go
        if (x < -20 || y < -20 || x > w + 20 || y > h + 20) continue
        const r = (dim ? 5 : 9 + 4 * Math.min(1.6, Math.log10(1 + s.seconds * 6))) * size
        g.globalAlpha = (dim ? 0.16 : 0.95) * go
        g.drawImage(light(color(s.kind), 0.24), x - r, y - r, 2 * r, 2 * r)
      }
    }
    const ring = (s: Sample, r: number, alpha: number) => {
      g.globalAlpha = alpha
      g.lineWidth = 2
      g.strokeStyle = line
      g.beginPath()
      g.arc(px(s.x!), py(s.y!), r, 0, 7)
      g.stroke()
    }
    for (const id of near.slice(0, 12)) if (byId.get(id)) ring(byId.get(id)!, 7, 0.45)
    if (me) ring(me, 11, 1)
    if (over && over !== me) ring(over, 9, 0.8)
    const sounding = heard.playing && heard.id !== null ? byId.get(heard.id) : undefined
    if (sounding && !still) for (const k of [0, 0.5]) {
      const f = (heardAt() * Math.max(1, Math.round(sounding.seconds * 1.5)) + k) % 1
      ring(sounding, 11 + f * 26, (1 - f) * 0.7)
    }
    if (t < 1 || (sounding && !still)) ask()
  }
  const ask = () => (frame ||= requestAnimationFrame(draw))
  $effect(() => {
    void [w, h, zoom, middle, stars, shown, chosen, near, over, clouds, heard.playing, heard.id]
    ask()
  })
  $effect(() => () => cancelAnimationFrame(frame))

  // ---- pointing, dragging, going nearer
  function at(x: number, y: number): Sample | null {
    let [best, found] = [14 ** 2, null as Sample | null]
    for (const s of stars) {
      if (shown && !shown.has(s.id)) continue
      const d = (px(s.x!) - x) ** 2 + (py(s.y!) - y) ** 2
      if (d < best) [best, found] = [d, s]
    }
    return found
  }
  const hold = (v: number) => Math.max(0, Math.min(1, v))
  function nearer(by: number, x = w / 2, y = h / 2) {
    const next = Math.max(1, Math.min(MOST, zoom * by))
    // What is under the pointer stays there.
    const [u, v] = [middle[0] + (x - w / 2) / ((w - 2 * EDGE) * zoom), middle[1] + (y - h / 2) / ((h - 2 * EDGE) * zoom)]
    cancelAnimationFrame(flight)
    middle = next === 1 ? [0.5, 0.5] : [hold(u - (x - w / 2) / ((w - 2 * EDGE) * next)), hold(v - (y - h / 2) / ((h - 2 * EDGE) * next))]
    zoom = next
  }
  let flight = 0
  function fly(z: number, m: [number, number]) {
    cancelAnimationFrame(flight)
    const [z0, m0, from] = [zoom, middle, performance.now()]
    const step = (now: number) => {
      const t = still ? 1 : Math.max(0, Math.min(1, (now - from) / 250))
      const e = 1 - (1 - t) ** 3
      zoom = z0 * (z / z0) ** e
      middle = [m0[0] + (m[0] - m0[0]) * e, m0[1] + (m[1] - m0[1]) * e]
      if (t < 1) flight = requestAnimationFrame(step)
    }
    flight = requestAnimationFrame(step)
  }
  $effect(() => () => cancelAnimationFrame(flight))
  /** The buttons go towards the chosen star. */
  function step(by: number) {
    const s = chosen === null ? undefined : byId.get(chosen)
    const z = Math.max(1, Math.min(MOST, zoom * by))
    fly(z, z === 1 ? [0.5, 0.5] : s && by > 1 ? [s.x!, s.y!] : middle)
  }
  const fingers = new Map<number, [number, number]>()
  let moved = false
  const spread = () => {
    const [a, b] = [...fingers.values()]
    return Math.hypot(a[0] - b[0], a[1] - b[1])
  }
  function down(e: PointerEvent) {
    if (e.button) return
    canvas.setPointerCapture(e.pointerId)
    fingers.set(e.pointerId, [e.offsetX, e.offsetY])
    moved = fingers.size > 1
  }
  function move(e: PointerEvent) {
    const from = fingers.get(e.pointerId)
    if (from) {
      const [dx, dy] = [e.offsetX - from[0], e.offsetY - from[1]]
      if (!moved && Math.hypot(dx, dy) < 5) return
      moved = dragging = true
      const before = fingers.size === 2 ? spread() : 0
      fingers.set(e.pointerId, [e.offsetX, e.offsetY])
      if (before) nearer(spread() / before, e.offsetX, e.offsetY)
      else middle = [hold(middle[0] - dx / ((w - 2 * EDGE) * zoom)), hold(middle[1] - dy / ((h - 2 * EDGE) * zoom))]
      over = null
      return
    }
    const s = at(e.offsetX, e.offsetY)
    if (s !== over) {
      over = s
      if (s) onpoint(s)
    }
  }
  function up(e: PointerEvent) {
    const was = fingers.delete(e.pointerId)
    dragging = false
    if (was && !moved && e.type === 'pointerup') {
      const s = at(e.offsetX, e.offsetY)
      if (s) onchoose(s)
    }
  }
  $effect(() => {
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      nearer(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)), e.offsetX, e.offsetY)
    }
    canvas.addEventListener('wheel', wheel, { passive: false })
    return () => canvas.removeEventListener('wheel', wheel)
  })
  // "More like this": all of them in the picture.
  $effect(() => {
    const group = near.slice(0, 12).concat(near.length && untrack(() => chosen) !== null ? [untrack(() => chosen)!] : []).map((id) => untrack(() => byId.get(id))).filter((s) => s !== undefined)
    if (!group.length) return
    untrack(() => {
      const [xs, ys] = [group.map((s) => s.x!), group.map((s) => s.y!)]
      const [a, b, c, d] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
      fly(Math.max(1, Math.min(8, 0.7 / Math.max(b - a, d - c, 0.01))), [(a + b) / 2, (c + d) / 2])
    })
  })
  // Chosen in the list: bring it into the picture.
  $effect(() => {
    const s = chosen === null ? undefined : byId.get(chosen)
    if (!s) return
    untrack(() => {
      const [x, y] = [px(s.x!), py(s.y!)]
      if (!near.length && (x < 20 || y < 20 || x > w - 20 || y > h - 20)) fly(zoom, [s.x!, s.y!])
    })
  })
</script>

<div class="galaxy" bind:clientWidth={w} bind:clientHeight={h}>
  <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role -->
  <canvas
    bind:this={canvas}
    class={{ over, dragging }}
    role="img"
    aria-label="Map of {stars.length.toLocaleString()} samples, alike sounds close together. The list has the same samples."
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onpointerleave={() => (over = null)}
  ></canvas>
  {#each labels as l (l.kind)}
    <span class="name" style:left="{l.left}px" style:top="{l.top}px" aria-hidden="true">{KIND_NAMES[l.kind]}</span>
  {/each}
  {#if over}
    <ChartTip x={px(over.x!)} y={Math.max(44, py(over.y!) - 16)} width={w}>
      <b>{over.name}</b><br />{[kindName(over.kind), lengthText(over.seconds), tuned(over)].filter(Boolean).join(' · ')}
    </ChartTip>
  {/if}
  <div class="zoom" role="group" aria-label="Map">
    <button class="icon" aria-label="Nearer" title="Nearer" disabled={zoom >= MOST} onclick={() => step(1.6)}><Plus size={18} /></button>
    <button class="icon" aria-label="Farther" title="Farther" disabled={zoom <= 1} onclick={() => step(1 / 1.6)}><Minus size={18} /></button>
    <button class="icon" aria-label="Whole map" title="Whole map" disabled={zoom <= 1} onclick={() => fly(1, [0.5, 0.5])}><Maximize size={18} /></button>
  </div>
</div>

<style>
  .galaxy {
    position: relative;
    min-height: 0;
    height: 100%;
    overflow: hidden;
    border-radius: var(--radius-lg);
    background: var(--picture);
  }
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    cursor: grab;
    touch-action: none;
  }
  canvas.over {
    cursor: pointer;
  }
  canvas.dragging {
    cursor: grabbing;
  }
  .name {
    position: absolute;
    transform: translate(-50%, -50%);
    font-size: var(--t-2);
    font-weight: 600;
    color: var(--picture-text);
    text-shadow: 0 0 var(--s-3) var(--picture), 0 0 var(--s-2) var(--picture);
    pointer-events: none;
    white-space: nowrap;
  }
  .zoom {
    position: absolute;
    right: var(--s-4);
    bottom: var(--s-4);
    display: flex;
    border-radius: var(--radius);
    background: var(--surface-2);
  }
</style>
