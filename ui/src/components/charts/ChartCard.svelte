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
    bare = false,
    children,
  }: {
    title: string
    subtitle?: string
    rows: (string | number)[][]
    head?: string[]
    wide?: boolean
    /** On the page itself, not in a card. */
    bare?: boolean
    children: Snippet
  } = $props()

  let table = $state(false)
</script>

<section class={['chart', { wide, bare, card: !bare }]}>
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
    gap: var(--s-5);
    min-width: 0;
  }
  .bare {
    position: relative;
  }
  .bare > header {
    position: absolute;
    top: 0;
    right: 0;
  }
  .bare > header > div {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .wide {
    grid-column: 1 / -1;
  }
  header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--s-5);
  }
  h2 {
    margin: 0;
    font-size: var(--t-3);
  }
  .sub {
    margin: var(--s-1) 0 0;
    color: var(--muted);
    font-size: var(--t-2);
  }
  .table {
    max-height: 260px;
    overflow: auto;
  }
  td.num {
    text-align: right;
  }
</style>
