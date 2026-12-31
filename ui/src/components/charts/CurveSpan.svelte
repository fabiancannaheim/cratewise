<script lang="ts">
  // One line against the span of others, over the frequencies. Point at it or use the arrow keys
  // to read a value.
  import { num, pitch as name } from '../../lib/reference.svelte'
  import ChartTip from './ChartTip.svelte'

  let { hz, mine, low, high, label, one }: { hz: number[]; mine: number[]; low: number[]; high: number[]; label: string; one: boolean } = $props()

  const [LEFT, RIGHT, BOTTOM, HEIGHT] = [34, 14, 22, 260]
  const TICKS = [31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
  let width = $state(0)
  let shown = $state<number | null>(null)

  const top = $derived(Math.ceil((Math.max(...mine, ...high) + 1) / 6) * 6)
  // Below this nobody hears a difference, and one silent band would flatten the rest.
  const floor = $derived(Math.max(top - 48, Math.floor((Math.min(...mine, ...low) - 1) / 6) * 6))
  const x = (i: number) => LEFT + (i / (hz.length - 1)) * (width - LEFT - RIGHT)
  const y = (v: number) => 6 + ((top - Math.max(floor, v)) / (top - floor)) * (HEIGHT - BOTTOM - 6)
  const line = (v: number[]) => v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`)
  const grid = $derived(Array.from({ length: Math.floor((top - floor) / 12) + 1 }, (_, i) => top - i * 12))
  const place = (f: number) => 3 * Math.log2(f / hz[0])
  const span = (i: number) => (one || low[i] === high[i] ? num(low[i]) : `${num(low[i])} to ${num(high[i])}`)

  function keydown(e: KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    e.stopPropagation()
    shown = shown === null ? 0 : Math.max(0, Math.min(hz.length - 1, shown + (e.key === 'ArrowRight' ? 1 : -1)))
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class="curve"
  bind:clientWidth={width}
  style:height="{HEIGHT}px"
  role="group"
  tabindex="0"
  aria-label="{label}. {shown === null ? 'Arrow keys to read' : `${name(hz[shown])}: my track ${num(mine[shown])} dB, references ${span(shown)} dB`}"
  onpointermove={(e) => (shown = Math.max(0, Math.min(hz.length - 1, Math.round(((e.clientX - e.currentTarget.getBoundingClientRect().left - LEFT) / (width - LEFT - RIGHT)) * (hz.length - 1)))))}
  onpointerleave={() => (shown = null)}
  onblur={() => (shown = null)}
  onkeydown={keydown}
>
  {#if width}
    <svg {width} height={HEIGHT} aria-hidden="true">
      {#each grid as v (v)}
        <line class="grid" x1={LEFT} x2={width} y1={y(v)} y2={y(v)} />
        <text class="side" x={LEFT - 6} y={y(v) + 4}>{num(v).replace('.0', '')}</text>
      {/each}
      {#each TICKS as t (t)}<text x={x(place(t))} y={HEIGHT - 4}>{t >= 1000 ? `${t / 1000}k` : t}</text>{/each}
      <polygon class="span" points={[...line(high), ...line(low).reverse()].join(' ')} />
      {#if one}<polyline class="ref" points={line(low).join(' ')} />{/if}
      <polyline class="mine" points={line(mine).join(' ')} />
      {#if shown !== null}
        <line class="at" x1={x(shown)} x2={x(shown)} y1="6" y2={HEIGHT - BOTTOM} />
        <circle cx={x(shown)} cy={y(mine[shown])} r="4" />
      {/if}
    </svg>
    {#if shown !== null}
      <ChartTip x={x(shown)} y={0} {width}>{name(hz[shown])} · my track <b>{num(mine[shown])}</b> · {one ? 'reference' : 'references'} <b>{span(shown)}</b></ChartTip>
    {/if}
  {/if}
</div>

<style>
  .curve {
    position: relative;
    min-width: 0;
    border-radius: var(--radius-sm);
  }
  svg {
    display: block;
  }
  .grid {
    stroke: var(--grid);
  }
  .span {
    fill: var(--series-other);
    fill-opacity: 0.45;
    stroke: var(--series-other);
    stroke-linejoin: round;
  }
  .ref,
  .mine {
    fill: none;
    stroke: var(--muted);
    stroke-width: 2;
    stroke-linejoin: round;
  }
  .mine {
    stroke: var(--accent);
  }
  .at {
    stroke: var(--border-strong);
  }
  circle {
    fill: var(--accent);
    stroke: var(--bg);
    stroke-width: 2;
  }
  text {
    fill: var(--faint);
    font-size: var(--t-1);
    text-anchor: middle;
    font-variant-numeric: tabular-nums;
  }
  .side {
    text-anchor: end;
  }
</style>
