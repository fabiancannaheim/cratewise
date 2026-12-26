<script lang="ts">
  // The one tooltip of all charts: the number first, then what it counts.
  import type { Snippet } from 'svelte'
  let { x, y, width, children }: { x: number; y: number; width: number; children: Snippet } = $props()
  let w = $state(120)
</script>

<div class="tip" bind:clientWidth={w} style:left="{Math.max(0, Math.min(width - w, x - w / 2))}px" style:top="{y}px" aria-hidden="true">
  {@render children()}
</div>

<style>
  .tip {
    position: absolute;
    z-index: 5;
    transform: translateY(-100%);
    padding: var(--s-2) var(--s-4);
    border-radius: var(--radius);
    background: var(--surface-4);
    box-shadow: var(--shadow-sm);
    font-size: var(--t-2);
    color: var(--muted);
    white-space: nowrap;
    pointer-events: none;
  }
  .tip :global(b) {
    color: var(--text);
    font-weight: 600;
  }
</style>
