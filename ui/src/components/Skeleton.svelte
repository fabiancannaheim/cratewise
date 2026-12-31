<script lang="ts">
  // Shimmering placeholder while something loads (instead of "Loading…").
  let {
    width = '100%',
    height = '14px',
    lines = 1,
    radius = 'var(--radius-sm)',
  }: { width?: string; height?: string; lines?: number; radius?: string } = $props()
</script>

<div class="stack" aria-hidden="true">
  {#each Array.from({ length: lines }, (_, i) => i) as i (i)}
    <div
      class="sk"
      style:width={lines > 1 && i === lines - 1 ? '60%' : width}
      style:height
      style:border-radius={radius}
    ></div>
  {/each}
</div>

<style>
  .stack {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
  }
  .sk {
    background: linear-gradient(90deg, var(--surface-2) 25%, var(--surface-3) 50%, var(--surface-2) 75%);
    background-size: 200% 100%;
    animation: cw-shimmer 1.4s linear infinite;
  }
</style>
