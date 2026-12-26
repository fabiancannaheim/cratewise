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
  {#each items as i (i.value)}
    <button
      aria-pressed={selected.includes(i.value)}
      class={{ off: selected.length > 0 && !selected.includes(i.value) }}
      onclick={() => onpick(i.value)}
      aria-label="{i.label}: {i.now} tracks"
    >
      <span class="name">{i.label}</span>
      <span class="track">
        <i class="all" style:width="{(i.all / max) * 100}%"></i>
        <i style:width="{(Math.min(i.now, i.all) / max) * 100}%" style:background={i.color}></i>
      </span>
      <span class="num">{i.now.toLocaleString()}</span>
    </button>
  {/each}
</div>

<style>
  .picks {
    display: grid;
  }
  button {
    display: grid;
    grid-template-columns: 84px 1fr 44px;
    gap: var(--s-4);
    min-height: 24px;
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
    position: relative;
    height: 8px;
  }
  i {
    position: absolute;
    inset: 0 auto 0 0;
    min-width: 2px;
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
    transition: width var(--slow) var(--ease);
  }
  .all {
    background: var(--chart-rest);
  }
  button:hover .all {
    background: var(--surface-4);
  }
</style>
