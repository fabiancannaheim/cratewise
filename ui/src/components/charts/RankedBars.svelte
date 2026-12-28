<script lang="ts">
  // A ranked list (genres, labels): name, a thin bar, the count. Rows are links.
  import type { Counted } from '../../lib/api'
  import { pct } from '../../lib/charts'

  let { data, link, total }: { data: Counted[]; link?: (v: string) => string; total: number } = $props()
  const max = $derived(Math.max(1, ...data.map((d) => d.n)))
</script>

<ol class="ranked">
  {#each data as d, i (d.value)}
    <li>
      <a href={link?.(d.value)} title="{d.value}: {d.n.toLocaleString()} songs · {pct(d.n, total)}">
        <span class="name">{d.value}</span>
        <span class="track"><span class="fill in-side" style:--i={i * 4} style:width="{(100 * d.n) / max}%"></span></span>
        <span class="n">{d.n.toLocaleString()}</span>
      </a>
    </li>
  {/each}
</ol>

<style>
  .ranked {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--s-1);
  }
  a {
    display: grid;
    grid-template-columns: minmax(0, 11rem) 1fr 3.5rem;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-2) var(--s-3);
    border-radius: var(--radius-sm);
    color: var(--text);
    text-decoration: none;
  }
  a:hover {
    background: var(--surface-2);
    text-decoration: none;
  }
  .name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .track {
    height: 8px;
  }
  .fill {
    display: block;
    height: 100%;
    min-width: 2px;
    background: linear-gradient(90deg, color-mix(in oklab, var(--wave-mid) 62%, var(--bg)), var(--wave-mid));
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  }
  a:hover .fill {
    background: var(--chart-hot);
  }
  .n {
    text-align: right;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }
</style>
