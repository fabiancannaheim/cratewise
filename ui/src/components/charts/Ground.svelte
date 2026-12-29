<script lang="ts" module>
  import type { Rgb } from '../../lib/space/gl'
  export type Look = { bg: Rgb; text: Rgb; muted: Rgb; accent: Rgb; ramp: Rgb[]; font: string }
</script>

<script lang="ts">
  // A land in 3D to put something on: it turns, can be seen from above, says which place is under the
  // pointer, and falls back to a flat picture where 3D is missing or too slow (D-104). What the
  // land is and what stands on it is up to the picture that uses it.
  import { Map as MapIcon, RotateCcw, RotateCw } from '@lucide/svelte'
  import type { Snippet } from 'svelte'
  import type { HTMLAttributes } from 'svelte/elements'
  import { prefersReducedMotion } from 'svelte/motion'
  import { camera, pick, place, project, type Camera } from '../../lib/space/camera'
  import { NX, NY, sample, Stage, type Scene } from '../../lib/space/gl'
  import { Pace, slow } from '../../lib/space/pace'
  import { forget, ink, paint } from '../../lib/space/paint'
  import { ui } from '../../lib/ui.svelte'

  let {
    step,
    mark,
    onpoint,
    onpress,
    front = 0.5,
    side = 0,
    top = 18,
    bottom = 44,
    tip,
    tools,
    ...rest
  }: Omit<HTMLAttributes<HTMLDivElement>, 'onclick'> & {
    /** Before every picture: what the land does now, and whether something still moves. */
    step: (dt: number) => { moves: boolean; scene?: Partial<Scene>; yaw?: number }
    /** Draws on top of the land. */
    mark: (g: CanvasRenderingContext2D, c: Camera, look: Look) => void
    onpoint: (uv: [number, number] | null, at: [number, number]) => void
    onpress: (uv: [number, number]) => void
    /** From how high and from which side it is seen at first. */
    front?: number
    side?: number
    top?: number
    bottom?: number
    tip?: Snippet<[Camera, number, number]>
    tools?: Snippet
  } = $props()

  const ABOVE = Math.PI / 2 - 0.002
  let box: HTMLDivElement
  let base: HTMLCanvasElement
  let over: HTMLCanvasElement
  let width = $state(0)
  let height = $state(0)
  let stage: Stage | null = null
  let flatOnly = $state(false)
  // svelte-ignore state_referenced_locally
  const start = { yaw: side, pitch: front }
  let turning = { ...start }
  let pitch = $state(start.pitch)
  let yaw = start.yaw
  let shot = $state.raw<Camera | null>(null)
  let land: Float32Array = new Float32Array(NX * NY * 3)
  const reduced = $derived(prefersReducedMotion.current)
  const fromAbove = $derived(pitch > 1.2)
  let look = $state.raw<Look | null>(null)

  /** Another land; the old one goes over into it when the picture says how far (`morph`). */
  export function setLand(next: Float32Array, before = next): void {
    land = next
    stage?.setLand(before, next)
  }
  export const heightAt = (u: number, v: number) => (u < -0.06 || u > 1.06 || v < -0.06 || v > 1.06 ? 0 : sample(land, u, v)[0])
  /** Something changed: at least one new picture. */
  export const wake = () => void (request ||= requestAnimationFrame(frame))

  // ---- the clock: only while something moves and the picture is on the screen
  const pace = new Pace()
  let seen = false
  let request = 0
  let before = 0
  let clock = 0
  function frame(now: number) {
    request = 0
    if (!width || !height || !look) return
    const dt = before ? Math.min(0.1, (now - before) / 1000) : 0.016
    if (before && stage && pace.tick(now - before)) flatten()
    clock += dt
    before = now
    const began = performance.now()
    const moves = draw(dt, look)
    if (stage && pace.timing) {
      stage.finish()
      if (pace.took(performance.now() - began)) flatten()
    }
    if (moves && seen) wake()
    else before = 0
  }
  function flatten() {
    stage?.end()
    stage = null
    flatOnly = true
    turning = { yaw: 0, pitch: ABOVE }
    yaw = 0
    pitch = ABOVE
    wake()
  }
  function draw(dt: number, l: Look): boolean {
    const ease = (a: number, b: number) => (reduced ? b : a + (b - a) * (1 - Math.exp(-9 * dt)))
    const now = step(dt)
    if (now.yaw && !flatOnly && !fromAbove) turning.yaw += now.yaw
    yaw = ease(yaw, turning.yaw)
    pitch = ease(pitch, turning.pitch)
    const c = camera({ yaw, pitch }, width, height, top, bottom)
    shot = c
    const rise = reduced ? 1 : Math.min(1, clock / 1.4)
    stage?.draw({
      camera: c, dpr: pace.coarse ? 1 : Math.min(devicePixelRatio || 1, 2), time: 0, light: ui.light,
      bg: l.bg, text: l.text, accent: l.accent, ramp: l.ramp, tint: l.accent, tinted: 0,
      rise, morph: 1, sun: 0.4, sway: [0, 30, 1], tempoSpan: 0, flat: 0,
      above: Math.max(0, Math.min(1, (pitch - 0.95) / 0.5)), rect: null, lift: 0, hover: null, lines: 34, fly: 1, songs: 0, size: 1,
      ...now.scene,
    })
    const dpr = Math.min(devicePixelRatio || 1, 2)
    const [w, h] = [Math.round(width * dpr), Math.round(height * dpr)]
    if (over.width !== w || over.height !== h) [over.width, over.height] = [w, h]
    const g = over.getContext('2d')!
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.clearRect(0, 0, width, height)
    if (!stage) plain(g, c, l)
    g.font = `13px ${l.font}`
    g.textBaseline = 'middle'
    g.lineJoin = 'round'
    mark(g, c, l)
    return now.moves || rise < 1 || Math.abs(turning.yaw - yaw) + Math.abs(turning.pitch - pitch) > 0.001
  }
  /** Without 3D: seen from above, the higher the brighter. */
  function plain(g: CanvasRenderingContext2D, c: Camera, l: Look) {
    const [nx, ny] = [160, 44]
    for (let i = 0; i < nx; i++)
      for (let j = 0; j < ny; j++) {
        const h = heightAt((i + 0.5) / nx, (j + 0.5) / ny)
        if (h < 0.02) continue
        const [a, b] = [project(c, place(i / nx, (j + 1) / ny)), project(c, place((i + 1) / nx, j / ny))]
        g.fillStyle = ink(l.ramp[Math.min(4, Math.floor((j / ny) * 5))], Math.min(1, 0.05 + h))
        g.fillRect(a[0], a[1], b[0] - a[0] + 0.5, b[1] - a[1] + 0.5)
      }
  }

  $effect(() => {
    void ui.light
    forget()
    look = {
      bg: paint('var(--bg)'), text: paint('var(--text)'), muted: paint('var(--muted)'), accent: paint('var(--accent)'),
      ramp: [1, 2, 3, 4, 5].map((i) => paint(`var(--energy-${i})`)), font: getComputedStyle(box).fontFamily,
    }
    wake()
  })
  $effect(() => {
    const begin = () => {
      stage = slow.yes ? null : Stage.on(base)
      if (!stage) return flatten()
      stage.setLand(land, land)
      wake()
    }
    const lost = (e: Event) => {
      e.preventDefault()
      stage = null
    }
    begin()
    base.addEventListener('webglcontextlost', lost)
    base.addEventListener('webglcontextrestored', begin)
    const eye = new IntersectionObserver(([e]) => {
      seen = e.isIntersecting
      if (seen) wake()
    })
    eye.observe(box)
    return () => {
      eye.disconnect()
      cancelAnimationFrame(request)
      base.removeEventListener('webglcontextlost', lost)
      base.removeEventListener('webglcontextrestored', begin)
      stage?.end()
      stage = null
    }
  })
  $effect(() => {
    void [width, height, reduced]
    wake()
  })

  // ---- the pointer
  let turn: { x: number; y: number; yaw: number; pitch: number } | null = null
  function under(e: MouseEvent): { uv: [number, number]; at: [number, number] } | null {
    if (!shot) return null
    const r = box.getBoundingClientRect()
    const at: [number, number] = [e.clientX - r.left, e.clientY - r.top]
    const [u, v] = pick(shot, ...at, heightAt)
    return { uv: [Math.max(0, Math.min(1, u)), Math.max(0, Math.min(1, v))], at }
  }
  function down(e: PointerEvent) {
    if (e.button !== 2 || flatOnly) return
    box.setPointerCapture(e.pointerId)
    turn = { x: e.clientX, y: e.clientY, ...turning }
    onpoint(null, [0, 0])
  }
  function move(e: PointerEvent) {
    if (turn) turning = { yaw: turn.yaw + (e.clientX - turn.x) * 0.006, pitch: Math.max(0.12, Math.min(ABOVE, turn.pitch + (e.clientY - turn.y) * 0.005)) }
    else {
      const p = under(e)
      if (p) onpoint(p.uv, p.at)
    }
    wake()
  }
  function click(e: MouseEvent) {
    const p = under(e)
    if (p) onpress(p.uv)
  }
  function spin(by: number) {
    turning = { yaw: turning.yaw + (by * Math.PI) / 6, pitch: fromAbove ? start.pitch : turning.pitch }
    wake()
  }
  function toAbove() {
    turning = fromAbove ? { ...start } : { yaw: 0, pitch: ABOVE }
    wake()
  }
</script>

<div class="land">
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div
    {...rest}
    class="view"
    bind:this={box}
    bind:clientWidth={width}
    bind:clientHeight={height}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={() => (turn = null)}
    onpointercancel={() => (turn = null)}
    onpointerleave={() => (onpoint(null, [0, 0]), wake())}
    onclick={click}
    oncontextmenu={(e) => e.preventDefault()}
  >
    <canvas bind:this={base} style:visibility={flatOnly ? 'hidden' : null} aria-hidden="true"></canvas>
    <canvas bind:this={over} class="over" aria-hidden="true"></canvas>
    {#if shot}{@render tip?.(shot, width, height)}{/if}
  </div>
  <div class="tools">
    {@render tools?.()}
    {#if !flatOnly}
      <button class="ghost icon" aria-label="Turn left" title="Turn left (or drag with the right mouse button)" onclick={() => spin(1)}><RotateCw size={17} /></button>
      <button class="ghost icon" aria-label="Turn right" title="Turn right (or drag with the right mouse button)" onclick={() => spin(-1)}><RotateCcw size={17} /></button>
      <button class="ghost icon" aria-pressed={fromAbove} aria-label="From above" title="From above" onclick={toAbove}><MapIcon size={17} /></button>
    {/if}
  </div>
</div>

<style>
  .land {
    position: relative;
    flex: 1;
    min-height: 0;
  }
  .view {
    position: absolute;
    inset: 0;
    cursor: pointer;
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
  .over {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .tools {
    position: absolute;
    top: var(--s-4);
    right: var(--s-6);
    display: flex;
  }
</style>
