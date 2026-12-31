<script lang="ts">
  // A few named kinds with their share (formats, sound quality); click to filter.
  let {
    items,
    selected = [],
    onpick,
    label,
  }: {
    items: { value: string; label: string; all: number; now: number; color: string }[]
    selected?: string[]
    onpick: (value: string) => void
    label: string
  } = $props()
  const max = $derived(Math.max(1, ...items.map((i) => i.all)))
</script>

<div class="picks" role="group" aria-label={label}>
  {#each items as i, k (i.value)}
    <button
      aria-pressed={selected.includes(i.value)}
      class={{ off: selected.length > 0 && !selected.includes(i.value) }}
      onclick={() => onpick(i.value)}
      aria-label="{i.label}: {i.now} songs"
    >
      <span class="name">{i.label}</span>
      <span class="track">
        <i class="all" style:width="{(i.all / max) * 100}%"></i>
        <i class="lit in-side" style:--i={k * 4} style:width="{(Math.min(i.now, i.all) / max) * 100}%" style:--c={i.color}></i>
      </span>
      <span class="num">{i.now.toLocaleString()}</span>
    </button>
  {/each}
</div>

<style>
  .picks {
    display: grid;
    gap: var(--s-1) 0;
  }
  button {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: var(--s-1) var(--s-4);
    align-content: center;
    min-height: 30px;
    padding: 0;
    border: 0;
    background: none;
    font-weight: 400;
    border-radius: var(--radius-sm);
  }
  button:hover:not(:disabled) {
    background: none;
    color: var(--chart-hot);
  }
  button[aria-pressed='true'] {
    font-weight: 600;
  }
  .name {
    text-align: left;
  }
  .num {
    text-align: right;
    color: var(--muted);
  }
  .off {
    opacity: 0.45;
  }
  .track {
    grid-row: 2;
    grid-column: 1 / -1;
    justify-self: stretch;
    position: relative;
    height: 4px;
  }
  i {
    position: absolute;
    inset: 0 auto 0 0;
    min-width: 2px;
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
    transition: width var(--slow) var(--ease);
  }
  i[style*="width: 0%"] {
    min-width: 0;
  }
  .lit {
    background: linear-gradient(90deg, color-mix(in oklab, var(--c) 62%, var(--bg)), var(--c));
  }
  .all {
    background: var(--chart-rest);
  }
  button:hover .all {
    background: var(--surface-4);
  }
</style>
