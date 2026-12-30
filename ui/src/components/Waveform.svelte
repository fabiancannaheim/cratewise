<script lang="ts">
  // Overview waveform in three frequency bands drawn on top of each other: lows (kick,
  // bass) blue, mids orange, highs (hats) white — like the "3 band" view of DJ software.
  // Optional: play position, click / drag to seek, hover shows the time.
  import { onMount } from 'svelte'
  import { duration as fmt } from '../lib/format'
  import { loadWave, type WaveData } from '../lib/waveform'

  let {
    trackId,
    duration = 0,
    position = null,
    getPosition,
    animate = false,
    onseek,
    height = 48,
    mirror = true,
  }: {
    trackId: number
    /** Length of the whole file (the waveform may cover only the first part). */
    duration?: number
    /** Play position in seconds, or null for no playhead. */
    position?: number | null
    /** For a smooth playhead while playing (called every frame when `animate`). */
    getPosition?: () => number
    animate?: boolean
    onseek?: (seconds: number) => void
    height?: number
    mirror?: boolean
  } = $props()

  const GAMMA = 1.6

  let canvas: HTMLCanvasElement
  let box: HTMLDivElement
  let wave = $state<WaveData | null>(null)
  let error = $state<string | null>(null)
  let width = $state(0)
  let hoverX = $state<number | null>(null)
  let dragging = false

  $effect(() => {
    const id = trackId
    wave = null
    error = null
    loadWave(id).then(
      (w) => id === trackId && (wave = w),
      (e: Error) => id === trackId && (error = e.message),
    )
  })

  const total = $derived(Math.max(duration || 0, wave?.seconds ?? 0) || 1)

  function css(name: string): string {
    return getComputedStyle(box).getPropertyValue(name).trim()
  }

  function draw(pos: number | null) {
    if (!canvas || !width) return
    const dpr = window.devicePixelRatio || 1
    const W = Math.round(width * dpr)
    const H = Math.round(height * dpr)
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W
      canvas.height = H
    }
    const ctx = canvas.getContext('2d')!
    ctx.clearRect(0, 0, W, H)
    const mid = mirror ? H / 2 : H
    const half = mirror ? H / 2 : H

    if (!wave) {
      ctx.fillStyle = css('--surface-4')
      ctx.fillRect(0, mid - dpr, W, 2 * dpr)
      return
    }
    // The part of the file the waveform covers (very long mixes: only the start).
    const covered = Math.min(W, Math.round((W * wave.seconds) / total))
    const cols = new Float32Array(covered * 4)
    for (let x = 0; x < covered; x++) {
      const a = Math.floor((x / covered) * wave.points)
      const b = Math.max(a + 1, Math.floor(((x + 1) / covered) * wave.points))
      let p = 0, l = 0, m = 0, h = 0 // prettier-ignore
      for (let i = a; i < b && i < wave.points; i++) {
        p = Math.max(p, wave.peak[i])
        l = Math.max(l, wave.low[i])
        m = Math.max(m, wave.mid[i])
        h = Math.max(h, wave.high[i])
      }
      // A gamma on the bands brings out kicks and breakdowns (values are 0..1).
      cols.set([p / 255, (l / 255) ** GAMMA, (m / 255) ** GAMMA, (h / 255) ** GAMMA], x * 4)
    }
    // band index in `cols`, colour, share of the height
    const layers: [number, string, number][] = [
      [0, css('--surface-4'), 1.0], // full peak outline, quiet
      [1, css('--wave-low'), 1.0],
      [2, css('--wave-mid'), 0.6],
      [3, css('--wave-high'), 0.32],
    ]
    for (const [band, color, share] of layers) {
      ctx.fillStyle = color
      ctx.beginPath()
      ctx.moveTo(0, mid)
      for (let x = 0; x < covered; x++) ctx.lineTo(x, mid - cols[x * 4 + band] * share * half)
      ctx.lineTo(covered, mid)
      if (mirror) for (let x = covered - 1; x >= 0; x--) ctx.lineTo(x, mid + cols[x * 4 + band] * share * half)
      ctx.closePath()
      ctx.fill()
    }
    if (covered < W) {
      ctx.fillStyle = css('--surface-4')
      for (let x = covered; x < W; x += 6 * dpr) ctx.fillRect(x, mid - dpr / 2, 3 * dpr, dpr)
    }
    if (pos !== null) {
      const px = Math.round((pos / total) * W)
      // What's already played gets dimmer, so the eye finds the position at once.
      ctx.globalCompositeOperation = 'source-atop'
      ctx.fillStyle = css('--bg')
      ctx.globalAlpha = 0.5
      ctx.fillRect(0, 0, px, H)
      ctx.globalAlpha = 1
      ctx.globalCompositeOperation = 'source-over'
      ctx.fillStyle = css('--text')
      ctx.fillRect(px - dpr, 0, 2 * dpr, H)
    }
  }

  // Redraw on data, size, position and theme changes; every frame while animating.
  $effect(() => {
    void wave
    void width
    void height
    const pos = position
    if (!animate || !getPosition) {
      draw(pos)
      return
    }
    let raf = 0
    const loop = () => {
      draw(getPosition!())
      raf = requestAnimationFrame(loop)
    }
    loop()
    return () => cancelAnimationFrame(raf)
  })

  onMount(() => {
    const ro = new ResizeObserver(() => (width = box.clientWidth))
    ro.observe(box)
    const mo = new MutationObserver(() => draw(position))
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => {
      ro.disconnect()
      mo.disconnect()
    }
  })

  function timeAt(clientX: number): number {
    const r = box.getBoundingClientRect()
    return Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * total
  }
  function down(e: PointerEvent) {
    if (!onseek) return
    dragging = true
    box.setPointerCapture(e.pointerId)
    onseek(timeAt(e.clientX))
  }
  function move(e: PointerEvent) {
    hoverX = e.clientX - box.getBoundingClientRect().left
    if (dragging) onseek?.(timeAt(e.clientX))
  }
  function up() {
    dragging = false
  }
  function key(e: KeyboardEvent) {
    if (!onseek || position === null) return
    if (e.key === 'ArrowRight') onseek(Math.min(total, position + 10))
    else if (e.key === 'ArrowLeft') onseek(Math.max(0, position - 10))
    else if (e.key === 'Home') onseek(0)
    else if (e.key === 'End') onseek(total)
    else return
    e.preventDefault()
    e.stopPropagation()
  }
</script>

<!-- role is 'slider' (interactive) whenever it can be focused -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div
  class={['wave', { seekable: !!onseek, loading: !wave && !error }]}
  bind:this={box}
  style:height="{height}px"
  role={onseek ? 'slider' : 'img'}
  aria-label={onseek ? 'Position' : 'Waveform'}
  aria-valuemin={onseek ? 0 : undefined}
  aria-valuemax={onseek ? Math.round(total) : undefined}
  aria-valuenow={onseek ? Math.round(position ?? 0) : undefined}
  tabindex={onseek ? 0 : -1}
  title={error ? `No waveform: ${error}` : undefined}
  onpointerdown={down}
  onpointermove={move}
  onpointerup={up}
  onpointerleave={() => (hoverX = null)}
  onkeydown={key}
>
  <canvas bind:this={canvas} style:width="100%" style:height="{height}px"></canvas>
  {#if onseek && hoverX !== null && width}
    <div class="hover" style:left="{hoverX}px"></div>
    <div class="tip num" style:left="{Math.max(22, Math.min(width - 22, hoverX))}px">
      {fmt((hoverX / width) * total)}
    </div>
  {/if}
</div>

<style>
  .wave {
    position: relative;
    width: 100%;
    touch-action: none;
    border-radius: var(--radius-sm);
  }
  .seekable {
    cursor: pointer;
  }
  canvas {
    display: block;
  }
  .loading canvas {
    animation: pulse 1.4s ease-in-out infinite alternate;
  }
  @keyframes pulse {
    from {
      opacity: 0.4;
    }
  }
  .hover {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 1px;
    background: color-mix(in srgb, var(--text) 55%, transparent);
    pointer-events: none;
  }
  .tip {
    position: absolute;
    top: 1px;
    transform: translateX(-50%);
    font-size: var(--t-2);
    font-weight: 600;
    padding: 0 var(--s-2);
    border-radius: var(--radius-sm);
    background: var(--surface-4);
    color: var(--text);
    pointer-events: none;
    white-space: nowrap;
  }
</style>
