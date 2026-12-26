<script lang="ts">
  // A track's waveform in one table row: lows blue, mids orange, highs white.
  import { smallWave } from '../lib/smallwaves.svelte'
  import { ui } from '../lib/ui.svelte'

  let { trackId, width, height = 20, fluid = false }: { trackId: number; width: number; height?: number; fluid?: boolean } = $props()
  let canvas: HTMLCanvasElement
  let wave = $state.raw<Uint8Array | null>(null)

  $effect(() => {
    const id = trackId
    wave = null
    smallWave(id).then((w) => id === trackId && (wave = w))
  })
  $effect(() => {
    void ui.light
    const dpr = window.devicePixelRatio || 1
    canvas.width = width * dpr
    canvas.height = height * dpr
    if (!wave) return
    const g = canvas.getContext('2d')!
    const css = getComputedStyle(canvas)
    const n = wave.length / 3
    const bars = Math.min(n, Math.floor(width / 2))
    g.scale(dpr, dpr)
    ;(['--wave-low', '--wave-mid', '--wave-high'] as const).forEach((name, band) => {
      g.fillStyle = css.getPropertyValue(name)
      for (let i = 0; i < bars; i++) {
        let v = 0
        for (let k = Math.floor((i * n) / bars); k < ((i + 1) * n) / bars; k++) v = Math.max(v, wave![band * n + k])
        const h = Math.max(band ? 0 : 1, (v / 255) ** 1.5 * height * [1, 0.62, 0.34][band])
        g.fillRect(i * 2, (height - h) / 2, 1.2, h)
      }
    })
  })
</script>

<canvas bind:this={canvas} style:width={fluid ? '100%' : `${width}px`} style:height="{height}px" aria-hidden="true"></canvas>
