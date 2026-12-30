<script lang="ts">
  // A few seconds of the song, large. It runs past a fixed line in the middle, as on the player:
  // what stands on the line is what you hear and where a cue goes. Drag to move, wheel to zoom.
  import { onMount } from 'svelte'
  import { LETTERS, type Beats, type Cue } from '../../lib/cues.svelte'

  let { data, cues, chosen, position, getPosition, running, seconds = $bindable(), onseek, onshift, height = 220 }: {
    data: Beats
    cues: Cue[]
    chosen: Cue | null
    position: number
    getPosition: () => number
    running: boolean
    /** How many seconds fit. */
    seconds: number
    onseek: (s: number) => void
    /** The beat grid is being corrected: its lines are in front, and Shift and dragging moves it, by so many ms. */
    onshift?: (ms: number) => void
    height?: number
  } = $props()

  const HEAD = 24
  let canvas: HTMLCanvasElement
  let box: HTMLDivElement
  let width = $state(0)
  let from: { x: number; at: number } | null = null
  let shifting: { x: number; ms: number } | null = $state.raw(null)

  function draw(at: number) {
    if (!canvas || !width) return
    const dpr = window.devicePixelRatio || 1
    const W = Math.round(width * dpr)
    const H = Math.round(height * dpr)
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W
      canvas.height = H
    }
    const style = getComputedStyle(box)
    const v = (name: string) => style.getPropertyValue(name).trim()
    const ctx = canvas.getContext('2d')!
    ctx.clearRect(0, 0, W, H)
    const top = HEAD * dpr
    const mid = top + (H - top) / 2
    const half = (H - top) / 2 - 4 * dpr
    const perPx = seconds / W
    const start = at - seconds / 2
    const x = (s: number) => (s - start) / perPx
    const w = data.wave

    // Loops lie behind everything.
    for (const c of cues) {
      if (c.end_ms === null) continue
      const a = Math.max(0, x(c.time_ms / 1000))
      const b = Math.min(W, x(c.end_ms / 1000))
      if (b <= a) continue
      ctx.globalAlpha = 0.18
      ctx.fillStyle = v(`--cue-${c.color}`)
      ctx.fillRect(a, top, b - a, H - top)
      ctx.globalAlpha = 1
    }

    // Beats as thin lines, the first of a bar stronger. While they are corrected they stand in front of the wave.
    const beats = () => {
    const every = (60 / (data.bpm || 120)) / perPx < 7 * dpr ? 4 : 1
    ctx.font = `600 ${12 * dpr}px ${style.fontFamily}`
    ctx.textBaseline = 'middle'
    let bars = 0
    for (const [ms, n] of data.beats) {
      if (n === 1) bars++
      const px = x(ms / 1000)
      if (px < 0) continue
      if (px > W) break
      if (every > 1 && n !== 1) continue
      if (onshift) {
        // In a colour the wave never has; a "1" is thicker, taller, and has the number of its bar.
        ctx.fillStyle = v('--cue-pink')
        if (n === 1) {
          ctx.fillRect(Math.round(px - 1.5 * dpr), 0, 3 * dpr, H)
          ctx.fillText(String(bars), px + 5 * dpr, (HEAD / 2) * dpr)
        } else ctx.fillRect(Math.round(px - dpr), top, 2 * dpr, H - top)
        continue
      }
      ctx.fillStyle = v(n === 1 ? '--muted' : '--border-strong')
      ctx.fillRect(Math.round(px), top, n === 1 ? Math.max(1, dpr) : 1, H - top)
    }
    // Where another tempo starts.
    if (onshift && data.sections.length > 1)
      for (const [i, [ms, bpm]] of data.sections.entries()) {
        const px = i ? x(ms / 1000) : 0
        if (!i || px < -120 * dpr || px > W) continue
        const text = `${Math.round(bpm * 100) / 100} BPM`
        ctx.fillStyle = v('--cue-pink')
        ctx.fillRect(px, H - 20 * dpr, ctx.measureText(text).width + 12 * dpr, 20 * dpr)
        ctx.fillStyle = v('--on-cue')
        ctx.fillText(text, px + 6 * dpr, H - 10 * dpr)
      }
    }
    if (!onshift) beats()

    const layers: [Uint8Array, string, number][] = [
      [w.peak, v('--surface-4'), 1],
      [w.low, v('--wave-low'), 1],
      [w.mid, v('--wave-mid'), 0.6],
      [w.high, v('--wave-high'), 0.32],
    ]
    const step = perPx * data.per_second
    for (const [band, fill, share] of layers) {
      ctx.fillStyle = fill
      for (let px = 0; px < W; px++) {
        const a = Math.floor((start + px * perPx) * data.per_second)
        if (a < 0 || a >= w.points) continue
        let top_ = 0
        for (let i = a; i < Math.max(a + 1, a + step) && i < w.points; i++) if (band[i] > top_) top_ = band[i]
        const h = (top_ / 255) ** (band === w.peak ? 1 : 1.6) * share * half
        ctx.fillRect(px, mid - h, 1, 2 * h)
      }
    }

    if (onshift) beats()

    // Cues: a line and a flag with the letter. Not over the numbers of the bars.
    for (const c of onshift ? [] : cues) {
      const px = x(c.time_ms / 1000)
      if (px < -160 * dpr || px > W) continue
      const text = [c.slot === null ? '' : LETTERS[c.slot], c.name].filter(Boolean).join(' ')
      ctx.fillStyle = v(`--cue-${c.color}`)
      ctx.fillRect(px - dpr, 0, 2 * dpr, H)
      const wide = text ? ctx.measureText(text).width + 12 * dpr : 12 * dpr
      ctx.fillRect(px - dpr, 0, wide, (HEAD - 4) * dpr)
      ctx.fillStyle = v('--on-cue')
      ctx.fillText(text, px + 5 * dpr, ((HEAD - 4) / 2) * dpr)
      if (c === chosen) {
        ctx.strokeStyle = v('--text')
        ctx.lineWidth = 2 * dpr
        ctx.strokeRect(px - dpr, dpr, wide, (HEAD - 5) * dpr)
      }
    }
    ctx.fillStyle = v(onshift ? '--accent' : '--text')
    ctx.fillRect(W / 2 - dpr, onshift ? 0 : top - 4 * dpr, 2 * dpr, H)
    if (onshift) {
      ctx.beginPath()
      ctx.moveTo(W / 2 - 8 * dpr, 0)
      ctx.lineTo(W / 2 + 8 * dpr, 0)
      ctx.lineTo(W / 2, 12 * dpr)
      ctx.fill()
    }
  }

  $effect(() => {
    void [data, cues, chosen, width, height, seconds, onshift]
    const at = position
    if (!running) {
      draw(at)
      return
    }
    let raf = 0
    const loop = () => {
      draw(getPosition())
      raf = requestAnimationFrame(loop)
    }
    loop()
    return () => cancelAnimationFrame(raf)
  })

  onMount(() => {
    const ro = new ResizeObserver(() => (width = box.clientWidth))
    ro.observe(box)
    const mo = new MutationObserver(() => draw(getPosition()))
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    // Not through Svelte: a wheel that zooms must be able to stop the page from scrolling.
    const wheel = (e: WheelEvent) => {
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) onseek(getPosition() + (e.deltaX / width) * seconds)
      else seconds = Math.max(2, Math.min(64, seconds * (e.deltaY > 0 ? 1.2 : 1 / 1.2)))
      e.preventDefault()
    }
    box.addEventListener('wheel', wheel, { passive: false })
    return () => {
      ro.disconnect()
      mo.disconnect()
      box.removeEventListener('wheel', wheel)
    }
  })

  function down(e: PointerEvent) {
    if (e.button !== 0) return
    if (onshift && e.shiftKey) shifting = { x: e.clientX, ms: 0 }
    else from = { x: e.clientX, at: getPosition() }
    box.setPointerCapture(e.pointerId)
  }
  function move(e: PointerEvent) {
    if (from) onseek(from.at - ((e.clientX - from.x) / width) * seconds)
    else if (shifting && onshift) {
      const ms = Math.round(((e.clientX - shifting.x) / width) * seconds * 1000)
      if (ms !== shifting.ms) onshift(ms - shifting.ms)
      shifting = { ...shifting, ms }
    }
  }
</script>

<div
  bind:this={box}
  class="big"
  style:height="{height}px"
  role="img"
  aria-label="The song around the line in the middle, with beats and cues"
  onpointerdown={down}
  onpointermove={move}
  onpointerup={() => (from = shifting = null)}
  onpointercancel={() => (from = shifting = null)}
  title="Drag to move, wheel to zoom"
>
  <canvas bind:this={canvas} style:height="{height}px"></canvas>
</div>

<style>
  .big {
    width: 100%;
    background: var(--well);
    border-radius: var(--radius);
    overflow: hidden;
    cursor: grab;
    touch-action: none;
  }
  .big:active {
    cursor: grabbing;
  }
  canvas {
    display: block;
    width: 100%;
  }
</style>
