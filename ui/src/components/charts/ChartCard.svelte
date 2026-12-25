<script lang="ts">
  // A chart in a card, with a title and a "Table" switch: every value in the chart can
  // also be read as plain rows (no hovering needed).
  import type { Snippet } from 'svelte'
  import { ChartColumn, Table2 } from '@lucide/svelte'

  let {
    title,
    subtitle,
    rows,
    head = ['', 'Tracks'],
    wide = false,
    children,
  }: {
    title: string
    subtitle?: string
    rows: (string | number)[][]
    head?: string[]
    wide?: boolean
    children: Snippet
  } = $props()

  let table = $state(false)
</script>

<section class={['card', 'chart', { wide }]}>
  <header>
    <div>
      <h2>{title}</h2>
      {#if subtitle}<p class="sub">{subtitle}</p>{/if}
    </div>
    <button
      class="icon"
      title={table ? 'Show as chart' : 'Show as table'}
      aria-label={table ? 'Show as chart' : 'Show as table'}
      aria-pressed={table}
      onclick={() => (table = !table)}
    >
      {#if table}<ChartColumn size={16} />{:else}<Table2 size={16} />{/if}
    </button>
  </header>
  {#if table}
    <div class="table">
      <table class="plain">
        <thead><tr>{#each head as h (h)}<th>{h}</th>{/each}</tr></thead>
        <tbody>
          {#each rows as r, i (i)}
            <tr>{#each r as c, j (j)}<td class={{ num: j > 0 && typeof c === 'number' }}>{typeof c === 'number' ? c.toLocaleString() : c}</td>{/each}</tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    {@render children()}
  {/if}
</section>

<style>
  .chart {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    min-width: 0;
  }
  .wide {
    grid-column: 1 / -1;
  }
  header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
  }
  h2 {
    margin: 0;
    font-size: 0.98rem;
  }
  .sub {
    margin: 0.15rem 0 0;
    color: var(--muted);
    font-size: 0.82rem;
  }
  .table {
    max-height: 260px;
    overflow: auto;
  }
  td.num {
    text-align: right;
  }
</style>
