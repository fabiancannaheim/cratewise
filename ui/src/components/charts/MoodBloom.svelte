<script lang="ts">
  // The moods as a flower: one petal per mood, as long as it has tracks. The quiet petals are
  // the whole library, the bright ones what matches now. Click a petal or its name to filter.
  import { labelColor, type Label } from '../../lib/labels.svelte'

  let {
    items,
    all,
    now,
    selected,
    onpick,
    height = 220,
  }: {
    items: Label[]
    all: Map<number, number>
    now: Map<number, number>
    selected: number[]
    onpick: (id: number) => void
    height?: number
  } = $props()

  let width = $state(0)
  let hover = $state<number | null>(null)
  const R = $derived(Math.min(height / 2 - 20, width / 2 - 74))
  const IN = 9
  const cx = $derived(width / 2)
  const cy = $derived(height / 2)
  const max = $derived(Math.max(1, ...items.map((l) => all.get(l.id) ?? 0)))
  const step = $derived((2 * Math.PI) / Math.max(5, items.length))
  const angle = (i: number) => i * step - Math.PI / 2
  const len = (n: number) => (n ? IN + 6 + Math.sqrt(n / max) * (R - IN - 6) : 0)

  function petal(i: number, n: number): string {
    const l = len(n)
    if (!l) return ''
    const a = angle(i)
    const at = (r: number, off: number) => `${cx + Math.cos(a + off) * r},${cy + Math.sin(a + off) * r}`
    const w = Math.min(0.5, step * 0.52)
    return `M${at(IN, 0)}C${at(l * 0.55, -w)} ${at(l * 0.98, -w * 0.85)} ${at(l, 0)}C${at(l * 0.98, w * 0.85)} ${at(l * 0.55, w)} ${at(IN, 0)}Z`
  }
  const off = (id: number) => selected.length > 0 && !selected.includes(id)
</script>

<div class="bloom" bind:clientWidth={width} style:height="{height}px" role="group" aria-label="Moods">
  {#if width && items.length}
    <svg {width} {height} aria-hidden="true">
      {#each [0.5, 1] as r (r)}<circle class="ring" {cx} {cy} r={R * r} />{/each}
      {#each items as l, i (l.id)}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <g class={{ off: off(l.id), hot: hover === l.id }} onclick={() => onpick(l.id)} onpointerenter={() => (hover = l.id)} onpointerleave={() => (hover = null)}>
          <path class="all" d={petal(i, all.get(l.id) ?? 0)} />
          <path class="now" d={petal(i, Math.min(now.get(l.id) ?? 0, all.get(l.id) ?? 0))} style:fill={labelColor(l)} />
        </g>
      {/each}
    </svg>
    {#each items as l, i (l.id)}
      {@const c = Math.cos(angle(i))}
      <button
        class={[c > 0.25 ? 'right' : c < -0.25 ? 'left' : 'mid', { off: off(l.id) }]}
        style:left="{cx + c * (R + 8)}px"
        style:top="{cy + Math.sin(angle(i)) * (R + 10)}px"
        aria-pressed={selected.includes(l.id)}
        aria-label="{l.name}: {now.get(l.id) ?? 0} tracks"
        onclick={() => onpick(l.id)}
        onpointerenter={() => (hover = l.id)}
        onpointerleave={() => (hover = null)}
      >
        {l.name} <span class="num">{(now.get(l.id) ?? 0).toLocaleString()}</span>
      </button>
    {/each}
  {/if}
</div>

<style>
  .bloom {
    position: relative;
    min-width: 0;
  }
  svg {
    display: block;
  }
  .ring {
    fill: none;
    stroke: var(--grid);
  }
  g {
    cursor: pointer;
    transition: opacity var(--fast);
  }
  .all {
    fill: var(--chart-rest);
  }
  .now {
    fill-opacity: 0.86;
    transition:
      d var(--slow) var(--ease),
      fill-opacity var(--fast);
  }
  g.hot .now {
    fill-opacity: 1;
  }
  g.off {
    opacity: 0.3;
  }
  button {
    position: absolute;
    min-height: 28px;
    padding: 0 var(--s-1);
    border: 0;
    background: none;
    font-size: var(--t-2);
    font-weight: 400;
    white-space: nowrap;
    transform: translate(-50%, -50%);
  }
  .right {
    transform: translate(0, -50%);
  }
  .left {
    transform: translate(-100%, -50%);
  }
  button:hover:not(:disabled) {
    background: none;
    color: var(--chart-hot);
  }
  button[aria-pressed='true'] {
    font-weight: 700;
  }
  button.off {
    color: var(--faint);
  }
  .num {
    color: var(--muted);
  }
</style>
