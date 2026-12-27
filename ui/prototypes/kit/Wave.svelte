<script lang="ts">
  import { opts, player, seek, waveOf, time, type Song } from './state.svelte'
  let { song, height = 48, click = true }: { song: Song; height?: number; click?: boolean } = $props()
  let canvas: HTMLCanvasElement
  let width = $state(0)
  const here = $derived(player.song?.id === song.id)
  const at = $derived(here ? player.at / song.dur : -1)
  $effect(() => {
    void opts.theme
    if (!width) return
    const dpr = Math.min(2, devicePixelRatio || 1), W = Math.round(width * dpr), H = Math.round(height * dpr)
    canvas.width = W
    canvas.height = H
    const c = canvas.getContext('2d')!, st = getComputedStyle(canvas), { n, d } = waveOf(song.base)
    const layers: [string, number, number, number][] = [['--surface-4', 0, 1, 1], ['--wave-low', 1, 1, 1.6], ['--wave-mid', 2, 0.6, 1.6], ['--wave-high', 3, 0.32, 1.6]]
    for (const [col, band, share, gamma] of layers) {
      c.fillStyle = st.getPropertyValue(col)
      for (let x = 0; x < W; x++) {
        let v = 0
        for (let i = Math.floor((x / W) * n); i < Math.max(Math.floor((x / W) * n) + 1, ((x + 1) / W) * n) && i < n; i++) v = Math.max(v, d[band * n + i])
        const h = (v / 255) ** gamma * share * H
        c.fillRect(x, (H - h) / 2, 1, h)
      }
    }
  })
  const share = (e: MouseEvent) => (e.clientX - canvas.getBoundingClientRect().left) / width
</script>

{#if click}
  <button class="wave" aria-label="Listen from here: {song.title}" tabindex="-1" style:height="{height}px" bind:clientWidth={width} onclick={(e) => { e.stopPropagation(); seek(song, share(e)) }}>
    <canvas bind:this={canvas}></canvas>
    {#if at >= 0}<i style:width="{at * 100}%"></i>{/if}
  </button>
  {#if height >= 64}<div class="times cap num"><span>{time(here ? player.at : 0)}</span><span>{time(song.dur)}</span></div>{/if}
{:else}
  <span class="wave" style:height="{height}px" bind:clientWidth={width}><canvas bind:this={canvas}></canvas>{#if at >= 0}<i style:width="{at * 100}%"></i>{/if}</span>
{/if}

<style>
  .wave { position: relative; display: block; width: 100%; min-height: 0 !important; padding: 0 !important; background: none !important; border: 0; border-radius: 4px; }
  canvas { display: block; width: 100%; height: 100%; }
  i { position: absolute; inset: 0 auto 0 0; background: color-mix(in srgb, var(--bg) 55%, transparent); border-right: 2px solid var(--text); pointer-events: none; }
  .times { display: flex; justify-content: space-between; margin-top: 4px; }
</style>
