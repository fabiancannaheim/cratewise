<script lang="ts" generics="T extends string | number">
  // Simple bar chart. Horizontal (labelled rows) or vertical (histogram). Bars are links.
  import type { Counted } from '../lib/api'

  let {
    data,
    vertical = false,
    link,
    label = (v: T) => String(v),
    height = 140,
    tickEvery = 10,
  }: {
    data: Counted<T>[]
    vertical?: boolean
    link?: (v: T) => string
    label?: (v: T) => string
    height?: number
    tickEvery?: number
  } = $props()

  const max = $derived(Math.max(1, ...data.map((d) => d.n)))
</script>

{#if vertical}
  <div class="hist" style="height: {height}px">
    {#each data as d (d.value)}
      <a
        class="col"
        href={link?.(d.value)}
        title="{label(d.value)}: {d.n.toLocaleString()}"
        style="height: {(100 * d.n) / max}%"
        aria-label="{label(d.value)}: {d.n}"
      ></a>
    {/each}
  </div>
  <div class="ticks">
    {#each data as d, i (d.value)}
      <span>{typeof d.value === 'number' && Number(d.value) % tickEvery === 0 ? label(d.value) : i === 0 ? label(d.value) : ''}</span>
    {/each}
  </div>
{:else}
  <div class="rows">
    {#each data as d (d.value)}
      <a class="name" href={link?.(d.value)}>{label(d.value)}</a>
      <div class="track"><div class="fill" style="width: {(100 * d.n) / max}%"></div></div>
      <span class="n">{d.n.toLocaleString()}</span>
    {/each}
  </div>
{/if}

<style>
  .hist {
    display: flex;
    align-items: flex-end;
    gap: 1px;
  }
  .col {
    flex: 1;
    min-height: 1px;
    background: var(--wave-low);
    opacity: 0.85;
  }
  .col:hover {
    opacity: 1;
    outline: 1px solid var(--text);
  }
  .ticks {
    display: flex;
    gap: 1px;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .ticks span {
    flex: 1;
    overflow: visible;
    white-space: nowrap;
    width: 0;
  }
  .rows {
    display: grid;
    grid-template-columns: max-content 1fr max-content;
    gap: var(--s-2) var(--s-4);
    align-items: center;
  }
  .name {
    color: var(--text);
  }
  .track {
    height: 10px;
    background: var(--surface-2);
    border-radius: var(--radius-sm);
    overflow: hidden;
  }
  .fill {
    height: 100%;
    background: var(--wave-low);
  }
  .n {
    text-align: right;
    font-variant-numeric: tabular-nums;
    color: var(--muted);
  }
</style>
