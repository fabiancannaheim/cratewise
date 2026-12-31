<script lang="ts">
  // Energy (0–1, rank within the library) as 5 segments, cool to hot.
  let { value, size = 'sm' }: { value: number | null | undefined; size?: 'sm' | 'md' } = $props()
  const filled = $derived(value == null ? 0 : Math.max(1, Math.ceil(value * 5)))
  const COLORS = [1, 2, 3, 4, 5].map((i) => `var(--energy-${i})`)
</script>

{#if value != null}
  <span class={['meter', size]} title="Energy {(value * 10).toFixed(1)} / 10 (compared with your library)">
    {#each COLORS as c, i (i)}
      <span class="seg" style:background={i < filled ? c : undefined}></span>
    {/each}
  </span>
{/if}

<style>
  .meter {
    display: inline-flex;
    align-items: flex-end;
    gap: var(--s-1);
  }
  .seg {
    width: 4px;
    border-radius: var(--radius-sm);
    background: var(--surface-4);
  }
  .seg:nth-child(1) { height: 4px; }
  .seg:nth-child(2) { height: 6px; }
  .seg:nth-child(3) { height: 8px; }
  .seg:nth-child(4) { height: 10px; }
  .seg:nth-child(5) { height: 13px; }
  .md {
    transform: scale(1.5);
    transform-origin: 0 50%;
  }
</style>
