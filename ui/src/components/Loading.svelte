<script lang="ts">
  // What stands where a list or page will be: grey rows while it loads, and when that fails,
  // what went wrong with a way to try again. Never "nothing here" for something unknown.
  import EmptyState from './EmptyState.svelte'
  import Skeleton from './Skeleton.svelte'
  import { CloudOff } from '@lucide/svelte'

  let { error = null, onretry, rows = 6, height = 'var(--row)' }: { error?: string | null; onretry?: () => void; rows?: number; height?: string } = $props()
</script>

{#if error}
  <div role="alert">
    <EmptyState icon={CloudOff} title="This didn’t load" text={error}>
      {#if onretry}<button class="primary" onclick={onretry}>Try again</button>{/if}
    </EmptyState>
  </div>
{:else}
  <div class="rows" aria-busy="true">
    <span class="sr-only">Loading</span>
    {#each Array.from({ length: rows }, (_, i) => i) as i (i)}<Skeleton {height} radius="var(--radius)" />{/each}
  </div>
{/if}

<style>
  .rows {
    display: grid;
    gap: var(--s-4);
    /* A quick answer shows no flicker. */
    animation: cw-fade-in var(--slow) var(--ease) var(--fast) backwards;
  }
</style>
