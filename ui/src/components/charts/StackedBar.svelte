<script lang="ts">
  // One whole split into parts (formats, quality): a tall segmented bar with each part's
  // share printed inside when it fits, a legend below with names and counts.
  import { navigate } from '../../lib/router.svelte'
  import { pct } from '../../lib/charts'

  type Part = { key: string; label: string; n: number; color: string; ink?: string; link?: Record<string, string> }
  let { parts, ariaLabel }: { parts: Part[]; ariaLabel: string } = $props()

  let width = $state(400)
  let hover = $state<string | null>(null)
  const shown = $derived(parts.filter((p) => p.n > 0))
  const total = $derived(shown.reduce((s, p) => s + p.n, 0))
  const GAP = 2
  const blocks = $derived.by(() => {
    // every part stays visible (at least 4 px); the rest is shared out by count
    const MIN = 4
    const free = width - GAP * Math.max(0, shown.length - 1)
    const raw = shown.map((p) => (free * p.n) / Math.max(1, total))
    const small = raw.filter((w) => w < MIN).length
    const bigSum = raw.filter((w) => w >= MIN).reduce((a, w) => a + w, 0)
    const scale = bigSum ? (free - small * MIN) / bigSum : 1
    let x = 0
    return shown.map((p, i) => {
      const w = raw[i] < MIN ? MIN : raw[i] * scale
      const b = { ...p, x, w, share: pct(p.n, total) }
      x += w + GAP
      return b
    })
  })
  const fits = (w: number, text: string) => w >= text.length * 7.2 + 14
  const hot = $derived(blocks.find((b) => b.key === hover))
</script>

<div class="stack" bind:clientWidth={width}>
  <div class="bar" role="group" aria-label={ariaLabel}>
    {#each blocks as b (b.key)}
      <button
        class="part"
        style:left="{b.x}px"
        style:width="{b.w}px"
        style:background={b.color}
        style:color={b.ink ?? 'var(--on-series)'}
        aria-label="{b.label}: {b.n} tracks, {b.share}"
        onpointerenter={() => (hover = b.key)}
        onpointerleave={() => (hover = null)}
        onfocus={() => (hover = b.key)}
        onblur={() => (hover = null)}
        onclick={() => b.link && navigate('library', b.link)}
        disabled={!b.link}
      >
        {#if fits(b.w, b.share)}{b.share}{/if}
      </button>
    {/each}
    {#if hot}
      <div class="tip" style:left="{Math.min(width - 60, Math.max(60, hot.x + hot.w / 2))}px" aria-hidden="true">
        <strong>{hot.n.toLocaleString()}</strong> <span>{hot.label} · {hot.share}</span>
      </div>
    {/if}
  </div>
  <ul class="legend">
    {#each blocks as b (b.key)}
      <li>
        <i style:background={b.color}></i>
        {b.label}
        <span class="n">{b.n.toLocaleString()}</span>
      </li>
    {/each}
  </ul>
</div>

<style>
  .stack {
    width: 100%;
  }
  .bar {
    position: relative;
    height: 28px;
  }
  .part {
    position: absolute;
    top: 0;
    height: 28px;
    padding: 0 0 0 var(--s-3);
    border: none;
    border-radius: var(--radius-sm);
    justify-content: flex-start;
    font-size: var(--t-2);
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    overflow: hidden;
    transition: filter var(--fast) var(--ease);
  }
  .part:hover:not(:disabled),
  .part:focus-visible {
    filter: brightness(1.15);
    background: inherit;
  }
  .part:disabled {
    opacity: 1;
    cursor: default;
  }
  .tip {
    position: absolute;
    bottom: 34px;
    transform: translateX(-50%);
    background: var(--surface-4);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: var(--s-2) var(--s-4);
    font-size: var(--t-2);
    white-space: nowrap;
    pointer-events: none;
    z-index: 2;
  }
  .tip span {
    color: var(--muted);
  }
  .legend {
    list-style: none;
    padding: 0;
    margin: var(--s-4) 0 0;
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2) var(--s-5);
    font-size: var(--t-2);
  }
  .legend li {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  .legend i {
    width: 10px;
    height: 10px;
    border-radius: var(--radius-sm);
  }
  .legend .n {
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }
</style>
