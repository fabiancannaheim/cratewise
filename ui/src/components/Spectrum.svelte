<script lang="ts">
  // Average spectrum of a track (computed on request: decoding takes a second or two).
  import { api, errorText } from '../lib/api'

  let { trackId }: { trackId: number } = $props()

  type Spec = { hz: number[]; db: number[]; cutoff_hz: number | null }
  let data = $state<Spec | null>(null)
  let error = $state<string | null>(null)

  $effect(() => {
    const id = trackId
    data = null
    error = null
    api
      .get<Spec>(`/api/tracks/${id}/spectrum`)
      .then((d) => {
        if (id === trackId) data = d
      })
      .catch((e) => {
        if (id === trackId) error = errorText(e)
      })
  })

  const W = 320
  const H = 120
  const MAX_HZ = 22050
  const TOP = 10
  const BOTTOM = -90
  const x = (hz: number) => (hz / MAX_HZ) * W
  const y = (db: number) => ((TOP - Math.max(BOTTOM, Math.min(TOP, db))) / (TOP - BOTTOM)) * H

  const line = $derived(data ? data.hz.map((hz, i) => `${x(hz).toFixed(1)},${y(data!.db[i]).toFixed(1)}`).join(' ') : '')
</script>

{#if error}
  <p class="error">{error}</p>
{:else if !data}
  <p class="muted">Measuring spectrum…</p>
{:else}
  <svg viewBox="0 0 {W} {H + 14}" width="100%" role="img" aria-label="Frequency spectrum">
    {#each [5000, 10000, 15000, 20000] as f (f)}
      <line x1={x(f)} x2={x(f)} y1="0" y2={H} class="grid" />
      <text x={x(f)} y={H + 11}>{f / 1000}k</text>
    {/each}
    {#if data.cutoff_hz}
      <line x1={x(data.cutoff_hz)} x2={x(data.cutoff_hz)} y1="0" y2={H} class="cut" />
    {/if}
    <polyline points="0,{H} {line} {W},{H}" class="area" />
    <polyline points={line} class="line" />
  </svg>
  <p class="muted small">
    Loudness per frequency. Real lossless audio usually reaches up to ~20–22 kHz; an MP3 source shows a hard
    cliff at 16–20 kHz{data.cutoff_hz ? ` (dashed line: ${(data.cutoff_hz / 1000).toFixed(1)} kHz)` : ''}.
  </p>
{/if}

<style>
  svg {
    display: block;
    background: var(--bg);
    border-radius: var(--radius);
  }
  .grid {
    stroke: var(--border);
    stroke-width: 0.5;
  }
  .cut {
    stroke: var(--warn);
    stroke-dasharray: 3 2;
    stroke-width: 1;
  }
  .area {
    fill: color-mix(in srgb, var(--wave-low) 25%, transparent);
    stroke: none;
  }
  .line {
    fill: none;
    stroke: var(--wave-low);
    stroke-width: 1;
  }
  text {
    fill: var(--muted);
    font-size: var(--t-2);
    text-anchor: middle;
  }
  .small {
    font-size: var(--t-2);
    margin: var(--s-2) 0 0;
  }
</style>
