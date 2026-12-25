<script lang="ts">
  // Energy (0–1, rank within the library) as 5 segments, cool to hot.
  let { value, size = 'sm' }: { value: number | null | undefined; size?: 'sm' | 'md' } = $props()
  const filled = $derived(value == null ? 0 : Math.max(1, Math.ceil(value * 5)))
  const COLORS = ['#4f8cff', '#3ec7c0', '#8bd45c', '#f2b543', '#f2665a']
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
    gap: 2px;
  }
  .seg {
    width: 4px;
    border-radius: 1px;
    background: var(--surface-4);
  }
  .sm .seg:nth-child(1) { height: 5px; }
  .sm .seg:nth-child(2) { height: 7px; }
  .sm .seg:nth-child(3) { height: 9px; }
  .sm .seg:nth-child(4) { height: 11px; }
  .sm .seg:nth-child(5) { height: 13px; }
  .md .seg {
    width: 7px;
  }
  .md .seg:nth-child(1) { height: 8px; }
  .md .seg:nth-child(2) { height: 11px; }
  .md .seg:nth-child(3) { height: 14px; }
  .md .seg:nth-child(4) { height: 17px; }
  .md .seg:nth-child(5) { height: 20px; }
</style>
