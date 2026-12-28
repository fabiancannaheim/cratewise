<script lang="ts">
  // The library as a landscape: tempo from left to right, energy from the calm front to the
  // intense back, and the more songs, the higher. A light wanders over it; every tempo sways at
  // its own speed, so all start together, drift apart and meet again. Drag over tempos to open
  // them, or let one genre family shape the land. What plays shows as a light, beating in time.
  // Drawn by hand on a canvas; the readout, the buttons and the keyboard are ordinary HTML.
  import { Pause, Play } from '@lucide/svelte'
  import { untrack } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { genreState } from '../../lib/genres.svelte'
  import { currentTime, player } from '../../lib/player.svelte'
  import { ui } from '../../lib/ui.svelte'
  import ChartTip from './ChartTip.svelte'

  export type Family = { id: number; name: string; color: string; n: number }
  let {
    data,
    families,
    familyId,
    playing = null,
    height = 460,
    onselect,
  }: {
    /** [genre id, BPM, energy step 0-9 or null, songs] */
    data: [number, number, number | null, number][]
    families: Family[]
    familyId: (genre: number) => number | undefined
    /** The song in the player, if its place is known. */
    playing?: { title: string; bpm: number; energy: number } | null
    height?: number
    onselect: (range: [number, number], family: number | null) => void
  } = $props()

  const ROWS = 30
  const COLS = 240
  const STILL = 'cratewise.overview-still'
  const NEAR = 0.84 // how wide the back is against the front
  const FLOOR = 34 // room for the scale

  let canvas: HTMLCanvasElement
  let box: HTMLDivElement
  let width = $state(0)
  let family = $state<number | null>(null)
  let hover = $state<number | null>(null) // a tempo
  let cursor = $state<number | null>(null)
  let drag = $state<[number, number] | null>(null)
  let paused = $state(localStorage.getItem(STILL) === 'yes')
  const reduced = $derived(prefersReducedMotion.current)

  const tempos = $derived(data.map((d) => d[1]))
  const lo = $derived(Math.min(...tempos) - 3)
  const hi = $derived(Math.max(...tempos) + 3)
  const mine = $derived(family === null ? data : data.filter((d) => familyId(d[0]) === family))
  const chosen = $derived(families.find((f) => f.id === family))
  const perTempo = $derived.by(() => {
    const out = new Map<number, number>()
    for (const [, b, , n] of mine) out.set(b, (out.get(b) ?? 0) + n)
    return out
  })
  const at = $derived(hover ?? cursor)
  const range = $derived(drag ? ([Math.min(...drag), Math.max(...drag)] as [number, number]) : null)
  const sum = (a: number, b: number) => [...perTempo].reduce((s, [t, n]) => s + (t >= a && t <= b ? n : 0), 0)
  /** What is played most at a tempo. */
  const genresAt = $derived.by(() => {
    const [a, b] = range ?? [at ?? 0, at ?? 0]
    const out = new Map<number, number>()
    for (const [g, t, , n] of mine) if (g && t >= a && t <= b) out.set(g, (out.get(g) ?? 0) + n)
    return [...out].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([g]) => genreState.byId.get(g)?.name).filter(Boolean)
  })

  // ---- the land: how many songs around each place, smoothed, the highest place = 1
  function shape(rows: typeof data): Float32Array {
    const steps = Array.from({ length: 11 }, () => new Float32Array(COLS)) // the last: energy not known
    for (const [, b, e, n] of rows) {
      const line = steps[e ?? 10]
      for (let c = 0; c < COLS; c++) {
        const d = lo + ((hi - lo) * c) / (COLS - 1) - b
        if (Math.abs(d) < 5) line[c] += n * Math.exp(-(d * d) / 3.4)
      }
    }
    const out = new Float32Array(ROWS * COLS)
    let top = 0
    for (let r = 0; r < ROWS; r++) {
      const e = (r / (ROWS - 1)) * 9
      for (const [k, line] of steps.entries()) {
        const w = k === 10 ? 0.12 : Math.exp(-((e - k) ** 2) / 1.3)
        if (w < 0.01) continue
        for (let c = 0; c < COLS; c++) out[r * COLS + c] += w * line[c]
      }
    }
    for (const v of out) top = Math.max(top, v)
    // Not in proportion: a few hundred songs at 125 BPM must not flatten everything else.
    for (let i = 0; i < out.length; i++) out[i] = top ? (out[i] / top) ** 0.62 : 0
    return out
  }
  const target = $derived(shape(mine))
  let from = new Float32Array(ROWS * COLS)
  let land = new Float32Array(ROWS * COLS)
  let morph = 1
  let tint = 0 // 0: the colours of energy, 1: the colour of the family
  let tintColor = [0, 0, 0]
  let born = 0

  // ---- colours, read from the theme
  type Rgb = number[]
  let look = { bg: [0, 0, 0] as Rgb, text: [0, 0, 0] as Rgb, faint: [0, 0, 0] as Rgb, accent: [0, 0, 0] as Rgb, energy: [] as Rgb[] }
  const css = (name: string): Rgb => {
    const hex = getComputedStyle(document.documentElement).getPropertyValue(name.replace(/^var\(|\)$/g, '')).trim()
    return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  }
  const mix = (a: Rgb, b: Rgb, t: number): Rgb => a.map((v, i) => v + (b[i] - v) * t)
  const ink = (c: Rgb, a = 1) => `rgb(${c.map(Math.round).join(' ')} / ${Math.max(0, Math.min(1, a)).toFixed(3)})`
  function byEnergy(t: number): Rgb {
    const x = Math.max(0, Math.min(3.999, t * 4))
    const i = Math.floor(x)
    return mix(look.energy[i], look.energy[i + 1], x - i)
  }

  // ---- where things are
  const cx = $derived(width / 2)
  const front = $derived(height - FLOOR)
  const back = $derived(height * 0.5)
  let sway = 0 // the view follows the pointer a little
  let swayTo = 0
  function place(u: number, z: number): [number, number] {
    const near = 1 / (1 + z * 0.8)
    const p = (near - 1 / 1.8) / (1 - 1 / 1.8)
    return [cx + (u - 0.5) * (width - 48) * (NEAR + (1 - NEAR) * p) + sway * z * 26, back + (front - back) * p]
  }
  const tall = (z: number) => height * 0.4 * (1 - z * 0.34)
  const toU = (tempo: number) => (tempo - lo) / (hi - lo)

  const beat = (seconds: number, bpm: number) => Math.exp(-(((seconds * bpm) / 60) % 1) * 4)

  /** `t`: seconds since the start. Returns whether something is still on its way. */
  function draw(t: number): boolean {
    const ctx = canvas.getContext('2d')!
    const dpr = Math.min(devicePixelRatio || 1, 2)
    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, height)
    ctx.lineJoin = ctx.lineCap = 'round'
    const light = ui.light
    const calm = reduced || paused

    morph = calm ? 1 : Math.min(1, morph + 0.035)
    const m = 1 - (1 - morph) ** 3
    const rise = reduced ? 1 : Math.min(1, t / 1.5)
    tint += ((family === null ? 0 : 1) - tint) * (calm ? 1 : 0.12)
    sway += (swayTo - sway) * (calm ? 0 : 0.08)
    for (let i = 0; i < land.length; i++) land[i] = from[i] + (target[i] - from[i]) * m

    // The light goes to and fro; the tempos drift apart for 14 seconds and come together again.
    const sun = 0.5 + 0.5 * Math.sin(t * 0.21 - 0.6)
    const drift = 14 - Math.abs((t % 28) - 14)
    const swell = new Float32Array(COLS)
    for (let c = 0; c < COLS; c++) {
      const tempo = lo + ((hi - lo) * c) / (COLS - 1)
      swell[c] = calm ? 1 : 1 + 0.055 * Math.sin((drift * tempo * Math.PI) / 60)
    }

    // The sky behind the intense end.
    const [, horizon] = place(0.5, 1)
    const hue = mix(byEnergy(0.95), tintColor, tint * 0.8)
    const glow = ctx.createRadialGradient(width * (0.2 + 0.6 * sun), horizon, 0, width * (0.2 + 0.6 * sun), horizon, width * 0.55)
    glow.addColorStop(0, ink(hue, (light ? 0.2 : 0.26) * rise))
    glow.addColorStop(0.45, ink(mix(mix(byEnergy(0.95), byEnergy(0), 0.6), tintColor, tint * 0.8), (light ? 0.09 : 0.12) * rise))
    glow.addColorStop(1, ink(hue, 0))
    ctx.fillStyle = glow
    ctx.fillRect(0, 0, width, height)

    const lit = at === null ? null : toU(at)
    const span = range && [toU(range[0] - 0.5), toU(range[1] + 0.5)]
    const xs = new Float32Array(COLS)
    const ys = new Float32Array(COLS)
    const LEVELS = 14
    for (let r = ROWS - 1; r >= 0; r--) {
      const z = r / (ROWS - 1)
      const base = place(0.5, z)[1]
      const foot = r ? place(0.5, (r - 1) / (ROWS - 1))[1] + 1 : base + 2 // down to the next line: no sky in between
      const high = tall(z)
      const color = mix(byEnergy(z), mix(tintColor, byEnergy(z), 0.22), tint)
      let peak = 0
      for (let c = 0; c < COLS; c++) {
        const u = c / (COLS - 1)
        const grown = Math.max(0, Math.min(1, rise * 1.7 - u * 0.7))
        let v = land[r * COLS + c] * swell[c] * (1 - (1 - grown) ** 3)
        if (lit !== null && !span) v *= 1 + 0.12 * Math.exp(-(((u - lit) * (hi - lo)) ** 2) / 4)
        peak = Math.max(peak, v)
        const p = place(u, z)
        xs[c] = p[0]
        ys[c] = p[1] - v * high
      }
      // The body hides what lies behind it and takes some of the light.
      ctx.beginPath()
      ctx.moveTo(xs[0], foot)
      for (let c = 0; c < COLS; c++) ctx.lineTo(xs[c], ys[c])
      ctx.lineTo(xs[COLS - 1], foot)
      ctx.closePath()
      ctx.fillStyle = ink(look.bg)
      ctx.fill()
      if (peak > 0.02) {
        const body = ctx.createLinearGradient(0, base - peak * high, 0, base)
        body.addColorStop(0, ink(color, light ? 0.5 : 0.42))
        body.addColorStop(1, ink(color, 0.02))
        ctx.fillStyle = body
        ctx.fill()
      }
      // The crest, brighter where it is high and where it faces the light.
      const paths = Array.from({ length: LEVELS }, () => new Path2D())
      const used = new Array<boolean>(LEVELS).fill(false)
      for (let c = 1; c < COLS; c++) {
        const u = c / (COLS - 1)
        const v = land[r * COLS + c]
        const facing = Math.max(-1, Math.min(1, ((ys[c - 1] - ys[c]) / (xs[c] - xs[c - 1])) * (u < sun ? 1 : -1) * -0.8))
        const close = Math.exp(-(((u - sun) / 0.22) ** 2))
        let b = 0.13 + 0.6 * v + 0.22 * close * (0.35 + v) + 0.16 * facing * v
        if (span) b = u >= span[0] && u <= span[1] ? b + 0.25 : b * 0.3
        else if (lit !== null) b += 0.5 * Math.exp(-(((u - lit) * (hi - lo)) ** 2) / 1.2)
        const k = Math.max(0, Math.min(LEVELS - 1, Math.floor(b * LEVELS)))
        paths[k].moveTo(xs[c - 1], ys[c - 1])
        paths[k].lineTo(xs[c], ys[c])
        used[k] = true
      }
      for (let k = 0; k < LEVELS; k++) {
        if (!used[k]) continue
        const b = (k + 1) / LEVELS
        ctx.strokeStyle = ink(mix(color, look.text, Math.max(0, b - 0.6) * (light ? 0.5 : 1.1)), 0.18 + b * 0.82)
        ctx.lineWidth = 0.8 + b * 1.1
        ctx.stroke(paths[k])
      }
    }

    // The scale at the front edge, and the tempo it is about.
    ctx.textAlign = 'center'
    ctx.font = `13px ${getComputedStyle(box).fontFamily}`
    const every = width / (hi - lo) > 5 ? 10 : 20
    for (let b = Math.ceil(lo / every) * every; b <= hi; b += every) {
      const [x] = place(toU(b), 0)
      if (x < 30 || x > width - 30) continue
      ctx.fillStyle = ink(look.faint)
      ctx.fillRect(x - 0.5, front + 5, 1, 5)
      ctx.fillText(String(b), x, front + 25)
    }
    if (span) {
      const a = place(span[0], 0)
      const b = place(span[1], 0)
      ctx.fillStyle = ink(look.accent)
      ctx.fillRect(a[0], front + 3, b[0] - a[0], 3)
    } else if (lit !== null) {
      ctx.fillStyle = ink(look.text)
      ctx.fillRect(place(lit, 0)[0] - 8, front + 3, 16, 3)
    }

    // What plays: a light over its place, beating in its tempo.
    if (playing && playing.bpm >= lo && playing.bpm <= hi) {
      const [u, z] = [toU(playing.bpm), Math.max(0, Math.min(1, playing.energy))]
      const r = Math.round(z * (ROWS - 1))
      const [x, ground] = place(u, z)
      const y = ground - land[r * COLS + Math.round(u * (COLS - 1))] * tall(z)
      const up = Math.max(24, y - 74)
      const hit = calm || !player.playing ? 0.35 : beat(currentTime(), playing.bpm)
      const ray = ctx.createLinearGradient(0, up, 0, y)
      ray.addColorStop(0, ink(look.accent, 0.95))
      ray.addColorStop(1, ink(look.accent, 0.25))
      ctx.strokeStyle = ray
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(x, up)
      ctx.lineTo(x, y)
      ctx.stroke()
      ctx.strokeStyle = ink(look.accent, hit * 0.8)
      ctx.beginPath()
      ctx.ellipse(x, y, 10 + (1 - hit) * 34, 4 + (1 - hit) * 12, 0, 0, Math.PI * 2)
      ctx.stroke()
      ctx.fillStyle = ink(look.accent)
      ctx.beginPath()
      ctx.arc(x, up, 5 + hit * 4, 0, Math.PI * 2)
      ctx.fill()
      ctx.font = `600 13px ${getComputedStyle(box).fontFamily}`
      const right = x < width * 0.72
      ctx.textAlign = right ? 'left' : 'right'
      const title = playing.title.length > 34 ? `${playing.title.slice(0, 33)}…` : playing.title
      const tw = ctx.measureText(title).width
      ctx.fillStyle = ink(look.bg, 0.82)
      ctx.fillRect(right ? x + 13 : x - 21 - tw, up - 11, tw + 8, 22)
      ctx.fillStyle = ink(look.text)
      ctx.fillText(title, right ? x + 17 : x - 17, up + 4.5)
    }
    return !calm || morph < 1 || rise < 1
  }

  // ---- the clock: only while the picture is on the screen
  let seen = false
  let request = 0
  let clock = 0
  let before = 0
  function frame(now: number) {
    request = 0
    if (!width || !look.energy.length) return
    // Thirty pictures a second are enough while nobody touches it.
    const quick = at !== null || morph < 1 || clock < 1.6
    if (!quick && now - before < 30) return wake()
    clock += before ? Math.min(0.1, (now - before) / 1000) : 0
    before = now
    if (draw(clock) && seen) wake()
    else before = 0
  }
  const wake = () => void (request ||= requestAnimationFrame(frame))
  $effect(() => {
    const eye = new IntersectionObserver(([e]) => {
      seen = e.isIntersecting
      if (seen) wake()
    })
    eye.observe(box)
    return () => {
      eye.disconnect()
      cancelAnimationFrame(request)
    }
  })
  $effect(() => {
    void ui.light
    look = {
      bg: css('--bg'), text: css('--text'), faint: css('--faint'), accent: css('--accent'),
      energy: [1, 2, 3, 4, 5].map((i) => css(`--energy-${i}`)),
    }
    if (chosen) tintColor = css(chosen.color)
    wake()
  })
  $effect(() => {
    void target
    untrack(() => {
      if (born++) from = land.slice()
      else from = target.slice()
      morph = born > 1 ? 0 : 1
      wake()
    })
  })
  $effect(() => {
    void [width, height, at, range, playing, paused, reduced, player.playing]
    wake()
  })

  /** The readout stands above the land, not on it. */
  const clear = $derived.by(() => {
    if (at === null || !width) return 0
    const c = Math.round(toU(at) * (COLS - 1))
    let y = height
    for (let r = 0; r < ROWS; r++)
      for (let k = Math.max(0, c - 14); k <= Math.min(COLS - 1, c + 14); k++) {
        const z = r / (ROWS - 1)
        y = Math.min(y, place(0.5, z)[1] - target[r * COLS + k] * tall(z) * 1.15)
      }
    return Math.max(64, y - 12)
  })

  // ---- pointer and keyboard
  function tempoAt(e: PointerEvent): number {
    const r = box.getBoundingClientRect()
    const u = (e.clientX - r.left - cx) / (width - 48) + 0.5
    return Math.round(Math.max(lo + 3, Math.min(hi - 3, lo + u * (hi - lo))))
  }
  function down(e: PointerEvent) {
    if (e.button) return
    box.setPointerCapture(e.pointerId)
    const t = tempoAt(e)
    drag = [t, t]
  }
  function move(e: PointerEvent) {
    hover = tempoAt(e)
    swayTo = ((e.clientX - box.getBoundingClientRect().left) / width - 0.5) * -2
    if (drag) drag = [drag[0], hover]
  }
  function up() {
    const r = range
    drag = null
    if (r) onselect(r, family)
  }
  let anchor = 0
  function keydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.altKey || e.metaKey) return
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      const most = [...perTempo].sort((a, b) => b[1] - a[1])[0]?.[0] ?? lo + 3
      const to = cursor === null ? most : Math.max(lo + 3, Math.min(hi - 3, cursor + (e.key === 'ArrowRight' ? 1 : -1)))
      if (!e.shiftKey) anchor = to
      cursor = to
      drag = e.shiftKey ? [anchor, to] : null
    } else if (e.key === 'Enter' && cursor !== null) {
      const r = range ?? ([cursor, cursor] as [number, number])
      drag = null
      onselect(r, family)
    } else return
    e.preventDefault()
    e.stopPropagation()
  }
  function toggle() {
    paused = !paused
    localStorage.setItem(STILL, paused ? 'yes' : 'no')
  }
  const songs = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'song' : 'songs'}`
</script>

<div class="land">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class="view"
    bind:this={box}
    bind:clientWidth={width}
    style:height="{height}px"
    role="group"
    tabindex="0"
    aria-label="Tempo and energy{chosen ? `, ${chosen.name}` : ''}. {at !== null ? `${at} BPM: ${songs(perTempo.get(at) ?? 0)}` : 'Arrow keys to read, Enter to open'}"
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={() => (drag = null)}
    onpointerleave={() => ((hover = null), (swayTo = 0))}
    onkeydown={keydown}
    onblur={() => ((cursor = null), (drag = null))}
  >
    <canvas bind:this={canvas} aria-hidden="true"></canvas>
    {#if at !== null && width}
      <ChartTip x={place(toU(at), 0)[0]} y={clear} {width}>
        {#if range && range[0] !== range[1]}
          <b>{songs(sum(...range))}</b> · {range[0]} to {range[1]} BPM
        {:else}<b>{at} BPM</b> · {songs(perTempo.get(at) ?? 0)}{/if}
        {#if genresAt.length}<br />{genresAt.join(', ')}{/if}
      </ChartTip>
    {/if}
  </div>
  <div class="under">
    <div class="picks" role="group" aria-label="Which music">
      <button aria-pressed={family === null} onclick={() => (family = null)}>All</button>
      {#each families as f (f.id)}
        <button aria-pressed={family === f.id} onclick={() => ((tintColor = css(f.color)), (family = family === f.id ? null : f.id))} style:--c={f.color}>
          <i></i>{f.name} <span class="num">{f.n.toLocaleString()}</span>
        </button>
      {/each}
    </div>
    {#if !reduced}
      <button class="icon ghost" onclick={toggle} aria-label={paused ? 'Move the picture' : 'Hold the picture still'} title={paused ? 'Move the picture' : 'Hold the picture still'}>{#if paused}<Play size={16} />{:else}<Pause size={16} />{/if}</button>
    {/if}
  </div>
</div>

<style>
  .view {
    position: relative;
    cursor: crosshair;
    touch-action: pan-y;
    user-select: none;
  }
  .view:focus-visible {
    outline-offset: -2px;
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
  }
  .under {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-5);
    padding: var(--s-4) var(--s-8) 0;
  }
  .picks {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .picks button {
    background: none;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-full);
    font-weight: 500;
  }
  .picks button:hover {
    background: var(--surface-2);
  }
  .picks button[aria-pressed='true'] {
    border-color: var(--text);
    background: var(--surface-3);
  }
  i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--c);
  }
  .num {
    color: var(--muted);
    font-weight: 400;
  }
</style>
