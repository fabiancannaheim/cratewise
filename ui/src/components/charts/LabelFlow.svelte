<script lang="ts">
  // Labels with an order, as one landscape: the day from morning to late night, a set from
  // opener to closing. The quiet hills are the whole library, the bright ones what matches
  // now. Click a place on the way to filter.
  import { labelColor, type Label } from '../../lib/labels.svelte'

  let {
    items,
    all,
    now,
    selected,
    onpick,
    label,
    height = 150,
  }: {
    items: Label[]
    all: Map<number, number>
    now: Map<number, number>
    selected: number[]
    onpick: (id: number) => void
    label: string
    height?: number
  } = $props()

  const uid = $props.id()
  const FOOT = 40
  let width = $state(0)
  let hover = $state<number | null>(null)
  const plot = $derived(height - FOOT)
  const band = $derived(items.length ? width / items.length : 0)
  const max = $derived(Math.max(1, ...items.map((l) => all.get(l.id) ?? 0)))
  const y = (n: number) => plot - (n / max) * (plot - 14)
  const x = (i: number) => (i + 0.5) * band

  /** A soft line through all points that never overshoots them. */
  function line(of: Map<number, number>): string {
    const pts: [number, number][] = [
      [0, y((of.get(items[0].id) ?? 0) * 0.55)],
      ...items.map((l, i): [number, number] => [x(i), y(of.get(l.id) ?? 0)]),
      [width, y((of.get(items[items.length - 1].id) ?? 0) * 0.55)],
    ]
    return pts.reduce((d, [px, py], i) => {
      if (!i) return `M${px},${py}`
      const [ax, ay] = pts[i - 1]
      const mid = (ax + px) / 2
      return `${d}C${mid},${ay} ${mid},${py} ${px},${py}`
    }, '')
  }
  const area = (of: Map<number, number>) => `${line(of)}L${width},${plot}L0,${plot}Z`
  const off = (id: number) => selected.length > 0 && !selected.includes(id)
</script>

<div class="flow" bind:clientWidth={width} style:height="{height}px" role="group" aria-label={label}>
  {#if width && items.length}
    <svg {width} height={plot + 4} aria-hidden="true">
      <defs>
        <linearGradient id="{uid}-c" gradientUnits="userSpaceOnUse" x1="0" x2={width}>
          {#each items as l, i (l.id)}<stop offset={(i + 0.5) / items.length} style:stop-color={labelColor(l)} style:stop-opacity={off(l.id) ? 0.25 : 1} />{/each}
        </linearGradient>
        <linearGradient id="{uid}-f" x2="0" y2="1"><stop offset="0" stop-color="white" stop-opacity="0.75" /><stop offset="1" stop-color="white" stop-opacity="0.1" /></linearGradient>
        <mask id="{uid}-m"><rect {width} height={plot} fill="url(#{uid}-f)" /></mask>
      </defs>
      <path class="all" d={area(all)} />
      <path d={area(now)} fill="url(#{uid}-c)" mask="url(#{uid}-m)" />
      <path d={line(now)} fill="none" stroke="url(#{uid}-c)" stroke-width="2.5" stroke-linecap="round" />
      {#each items as l, i (l.id)}
        <line x1={x(i)} x2={x(i)} y1={y(now.get(l.id) ?? 0)} y2={plot} class={{ hot: hover === l.id || selected.includes(l.id) }} />
        <circle cx={x(i)} cy={y(now.get(l.id) ?? 0)} r={hover === l.id || selected.includes(l.id) ? 6 : 4} style:fill={labelColor(l)} class={{ off: off(l.id) }} />
      {/each}
    </svg>
    {#each items as l, i (l.id)}
      <button
        style:left="{i * band}px"
        style:width="{band}px"
        class={{ off: off(l.id) }}
        aria-pressed={selected.includes(l.id)}
        aria-label="{l.name}: {now.get(l.id) ?? 0} tracks"
        title={l.name}
        onclick={() => onpick(l.id)}
        onpointerenter={() => (hover = l.id)}
        onpointerleave={() => (hover = null)}
        onfocus={() => (hover = l.id)}
        onblur={() => (hover = null)}
      >
        <span class="clip">{l.name}</span>{' '}<span class="num">{(now.get(l.id) ?? 0).toLocaleString()}</span>
      </button>
    {/each}
  {/if}
</div>

<style>
  .flow {
    position: relative;
    min-width: 0;
  }
  svg {
    display: block;
    overflow: visible;
  }
  path {
    transition: d var(--slow) var(--ease);
  }
  .all {
    fill: var(--chart-rest);
    opacity: 0.55;
  }
  line {
    stroke: var(--border-strong);
  }
  line.hot {
    stroke: var(--text);
  }
  circle {
    stroke: var(--bg);
    stroke-width: 2;
    transition:
      cy var(--slow) var(--ease),
      r var(--fast);
  }
  circle.off {
    opacity: 0.45;
  }
  button {
    position: absolute;
    inset: 0 auto 0 auto;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: flex-end;
    gap: 0;
    padding: 0 var(--s-1);
    border: 0;
    background: none;
    font-size: var(--t-2);
    font-weight: 400;
    line-height: 1.35;
    color: var(--text);
  }
  button:hover:not(:disabled) {
    background: none;
    color: var(--chart-hot);
  }
  button .clip {
    max-width: 100%;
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
