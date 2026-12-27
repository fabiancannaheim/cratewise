<script lang="ts">
  // Stacked bar: how much of a playlist is owned / other edit / to check / missing.
  import type { MatchCounts, MatchStatus } from '../lib/api'
  import { ORDER, STATUS } from '../lib/match'

  let {
    counts,
    height = 8,
    active = null,
    onpick,
  }: {
    counts: MatchCounts
    height?: number
    active?: MatchStatus | null
    onpick?: (s: MatchStatus) => void
  } = $props()

  const total = $derived(ORDER.reduce((n, s) => n + counts[s], 0))
</script>

<!-- clickable parts: a group of buttons; display only: one image with a summary -->
<div
  class="bar"
  style:height="{height}px"
  role={onpick ? 'group' : 'img'}
  aria-label={ORDER.map((s) => `${counts[s]} ${STATUS[s].short}`).join(', ')}
>
  {#each ORDER as s (s)}
    {#if counts[s] > 0}
      <button
        aria-hidden={onpick ? undefined : 'true'}
        class={['seg', { dim: active && active !== s }]}
        style:flex-grow={counts[s]}
        style:background={STATUS[s].fill}
        title="{counts[s]} {STATUS[s].label.toLowerCase()} ({Math.round((100 * counts[s]) / total)} %)"
        tabindex={onpick ? 0 : -1}
        disabled={!onpick}
        onclick={() => onpick?.(s)}
        aria-label="{counts[s]} {STATUS[s].label}"
      ></button>
    {/if}
  {/each}
  {#if total === 0}<div class="seg empty"></div>{/if}
</div>

<style>
  .bar {
    display: flex;
    gap: var(--s-1);
    width: 100%;
    border-radius: var(--r-full);
    overflow: hidden;
    background: var(--surface-2);
  }
  .seg {
    flex-basis: 0;
    min-width: 3px;
    min-height: 0;
    border: none;
    border-radius: 0;
    padding: 0;
    transition: opacity var(--slow);
  }
  .seg:disabled {
    opacity: 1;
    cursor: default;
  }
  .seg:not(:disabled):hover {
    filter: brightness(1.15);
  }
  .seg.dim {
    opacity: 0.3 !important;
  }
  .empty {
    flex-grow: 1;
    background: transparent;
  }
</style>
