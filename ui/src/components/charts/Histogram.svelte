<script lang="ts">
  // Column chart over consecutive whole numbers (BPM, years). Hover or arrow keys show
  // the exact count; click a column or drag across several to open that range.
  import type { Counted } from '../../lib/api'
  import { columnPath, niceTicks, pct } from '../../lib/charts'

  type Zone = { from: number; to: number; label: string }

  let {
    data,
    height = 180,
    zones = [],
    tickEvery = 10,
    unit = 'tracks',
    name = (v: number) => String(v),
    onpick,
    ariaLabel,
  }: {
    data: Counted<number>[]
    height?: number
    zones?: Zone[]
    tickEvery?: number
    unit?: string
    name?: (v: number) => string
    onpick?: (lo: number, hi: number) => void
    ariaLabel: string
  } = $props()

  let width = $state(600)
  let hover = $state<number | null>(null) // index
  let dragFrom = $state<number | null>(null)
  let dragTo = $state<number | null>(null)

  const LEFT = 34
  const TOP = $derived(zones.length ? 20 : 6)
  const BOTTOM = 22
  const plotW = $derived(Math.max(10, width - LEFT - 4))
  const plotH = $derived(height - TOP - BOTTOM)
  const total = $derived(data.reduce((s, d) => s + d.n, 0))
  const ticks = $derived(niceTicks(Math.max(1, ...data.map((d) => d.n))))
  const top = $derived(ticks[ticks.length - 1] || 1)
  const band = $derived(plotW / Math.max(1, data.length))
  const gap = $derived(band < 7 ? 1 : 2)
  const barW = $derived(Math.min(24, Math.max(1, band - gap)))
  const x = (i: number) => LEFT + i * band + (band - barW) / 2
  const y = (n: number) => TOP + plotH - (plotH * n) / top
  const indexOf = (v: number) => v - (data[0]?.value ?? 0)

  const sel = $derived(
    dragFrom !== null && dragTo !== null ? [Math.min(dragFrom, dragTo), Math.max(dragFrom, dragTo)] : null,
  )
  const selN = $derived(sel ? data.slice(sel[0], sel[1] + 1).reduce((s, d) => s + d.n, 0) : 0)

  function at(e: PointerEvent): number {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect()
    const i = Math.floor((e.clientX - r.left - LEFT) / band)
    return Math.max(0, Math.min(data.length - 1, i))
  }
  function down(e: PointerEvent) {
    if (!onpick || e.button !== 0) return
    ;(e.currentTarget as SVGElement).setPointerCapture(e.pointerId)
    dragFrom = dragTo = at(e)
  }
  function move(e: PointerEvent) {
    hover = at(e)
    if (dragFrom !== null) dragTo = hover
  }
  function up() {
    if (sel && onpick) onpick(data[sel[0]].value, data[sel[1]].value)
    dragFrom = dragTo = null
  }
  function key(e: KeyboardEvent) {
    const i = hover ?? data.findIndex((d) => d.n > 0)
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault()
      hover = Math.max(0, Math.min(data.length - 1, i + (e.key === 'ArrowRight' ? 1 : -1)))
    } else if (e.key === 'Enter' && onpick && i >= 0) {
      onpick(data[i].value, data[i].value)
    }
  }

  const tip = $derived.by(() => {
    if (sel && sel[1] > sel[0])
      return { i: (sel[0] + sel[1]) / 2, value: selN, label: `${name(data[sel[0]].value)}–${name(data[sel[1]].value)}` }
    if (hover === null || !data[hover]) return null
    return { i: hover, value: data[hover].n, label: name(data[hover].value) }
  })
</script>

<div class="hist" bind:clientWidth={width}>
  <!-- keyboard: arrows move, Enter opens; the live tooltip below reads the value -->
  <svg
    {width}
    {height}
    role="slider"
    tabindex="0"
    aria-label={ariaLabel}
    aria-valuemin={data[0]?.value}
    aria-valuemax={data[data.length - 1]?.value}
    aria-valuenow={hover !== null ? data[hover]?.value : data[0]?.value}
    aria-valuetext={tip ? `${tip.label}: ${tip.value} ${unit}` : undefined}
    class={{ pickable: !!onpick }}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointerleave={() => dragFrom === null && (hover = null)}
    onkeydown={key}
    onblur={() => (hover = null)}
  >
    {#each zones as z (z.label)}
      <g class="zone">
        <rect x={x(indexOf(z.from)) - gap / 2} y={TOP} width={(indexOf(z.to) - indexOf(z.from) + 1) * band} height={plotH} />
        <text x={x(indexOf(z.from)) - gap / 2 + 2} y={TOP - 6}>{z.label}</text>
      </g>
    {/each}
    {#each ticks as t (t)}
      <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={y(t)} y2={y(t)} />
      <text class="ytick" x={LEFT - 6} y={y(t)}>{t >= 10000 ? `${t / 1000}K` : t.toLocaleString()}</text>
    {/each}
    {#each data as d, i (d.value)}
      <path
        class={['col', { hot: hover === i, dim: sel !== null && (i < sel[0] || i > sel[1]) }]}
        d={columnPath(x(i), y(d.n), barW, TOP + plotH - y(d.n), barW < 6 ? 1.5 : 4)}
      />
      {#if d.value % tickEvery === 0}
        <text class="xtick" x={x(i) + barW / 2} y={height - 6}>{name(d.value)}</text>
      {/if}
    {/each}
    {#if hover !== null && !sel}
      <rect class="cursor" x={LEFT + hover * band} y={TOP} width={band} height={plotH} />
    {/if}
  </svg>
  {#if tip}
    <div class="tip" style:left="{Math.min(width - 70, Math.max(70, LEFT + (tip.i + 0.5) * band))}px" aria-hidden="true">
      <strong>{tip.value.toLocaleString()}</strong>
      <span>{tip.label} · {pct(tip.value, total)}</span>
    </div>
  {/if}
</div>

<style>
  .hist {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
    touch-action: none;
    user-select: none;
  }
  svg:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
    border-radius: var(--radius-sm);
  }
  .pickable {
    cursor: crosshair;
  }
  .col {
    fill: var(--accent);
    transition: opacity var(--fast) var(--ease);
  }
  .col.hot {
    fill: var(--accent-hover);
  }
  .col.dim {
    opacity: 0.25;
  }
  .cursor {
    fill: var(--text);
    opacity: 0.06;
    pointer-events: none;
  }
  .grid {
    stroke: var(--border);
    stroke-width: 1;
  }
  .zone rect {
    fill: var(--surface-2);
  }
  .zone text {
    fill: var(--muted);
    font-size: var(--t-1);
    font-weight: 500;
  }
  .ytick,
  .xtick {
    fill: var(--faint);
    font-size: var(--t-1);
    font-variant-numeric: tabular-nums;
  }
  .ytick {
    text-anchor: end;
    dominant-baseline: middle;
  }
  .xtick {
    text-anchor: middle;
  }
  .tip {
    position: absolute;
    top: 0;
    transform: translate(-50%, -105%);
    background: var(--surface-4);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: var(--s-2) var(--s-4);
    font-size: var(--t-1);
    white-space: nowrap;
    pointer-events: none;
    display: flex;
    gap: var(--s-3);
    align-items: baseline;
    z-index: 2;
  }
  .tip strong {
    font-size: var(--t-2);
  }
  .tip span {
    color: var(--muted);
  }
</style>
