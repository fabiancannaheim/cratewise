<script lang="ts">
  // How the energy runs through a playlist, as a small mirrored shape: tells lists apart at a
  // glance (a warm-up climbs, a peak-time list stays hot).
  let { values, height = 28 }: { values: number[]; height?: number } = $props()
  const step = (v: number) => Math.max(1, Math.ceil(v * 5))
  const words = ['calm', 'easy', 'medium', 'strong', 'intense']
  const about = $derived(
    values.length ? `Energy: starts ${words[step(values[0]) - 1]}, ends ${words[step(values[values.length - 1]) - 1]}` : '',
  )
</script>

{#if values.length}
  <div class="shape" role="img" aria-label={about} title={about} style:height="{height}px">
    {#each values as v, i (i)}<i style:height="{12 + 88 * v}%" style:background="var(--energy-{step(v)})"></i>{/each}
  </div>
{/if}

<style>
  .shape {
    display: flex;
    align-items: center;
    gap: var(--s-1);
  }
  i {
    flex: 1;
    max-width: 16px;
    border-radius: var(--radius-sm);
  }
</style>
