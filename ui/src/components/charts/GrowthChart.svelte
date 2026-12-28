<script lang="ts">
  // How the library grew: tracks in total per month (file dates), as a line over a
  // light wash. A crosshair snaps to the nearest month; the tooltip gives that month.
  import type { Counted } from '../../lib/api'
  import { niceTicks } from '../../lib/charts'

  let { data, height = 180 }: { data: Counted[]; height?: number } = $props()

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

  // every month from the first to the last, with a running total
  const points = $derived.by(() => {
    if (!data.length) return []
    const have = new Map(data.map((d) => [d.value, d.n]))
    let [y, m] = data[0].value.split('-').map(Number)
    const [y1, m1] = data[data.length - 1].value.split('-').map(Number)
    const out: { y: number; m: number; added: number; total: number }[] = []
    let total = 0
    while (y < y1 || (y === y1 && m <= m1)) {
      const added = have.get(`${y}-${String(m).padStart(2, '0')}`) ?? 0
      total += added
      out.push({ y, m, added, total })
      if (++m > 12) (m = 1), y++
    }
    return out
  })

  let width = $state(600)
  let hover = $state<number | null>(null)
  const LEFT = 44
  const TOP = 8
  const BOTTOM = 22
  const plotW = $derived(Math.max(10, width - LEFT - 8))
  const plotH = $derived(height - TOP - BOTTOM)
  const uid = $props.id()
  const most = $derived(Math.max(1, ...points.map((p) => p.added)))
  const ticks = $derived(niceTicks(points[points.length - 1]?.total ?? 1))
  const top = $derived(ticks[ticks.length - 1] || 1)
  const x = (i: number) => LEFT + (points.length > 1 ? (plotW * i) / (points.length - 1) : plotW / 2)
  const y = (n: number) => TOP + plotH - (plotH * n) / top
  const line = $derived(points.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(p.total)}`).join(' '))
  const area = $derived(points.length ? `${line} L${x(points.length - 1)},${TOP + plotH} L${x(0)},${TOP + plotH} Z` : '')
  // a year label every n years, so they never touch
  const years = $derived.by(() => {
    const ys = points.map((p, i) => ({ ...p, i })).filter((p) => p.m === 1 || p.i === 0)
    const every = Math.max(1, Math.ceil((ys.length * 44) / plotW))
    return ys.filter((p) => p.y % every === 0)
  })

  function move(e: PointerEvent) {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect()
    const f = (e.clientX - r.left - LEFT) / plotW
    hover = Math.max(0, Math.min(points.length - 1, Math.round(f * (points.length - 1))))
  }
  function key(e: KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    const i = hover ?? points.length - 1
    hover = Math.max(0, Math.min(points.length - 1, i + (e.key === 'ArrowRight' ? 1 : -1)))
  }
  const hp = $derived(hover !== null ? points[hover] : null)
</script>

<div class="growth" bind:clientWidth={width}>
  <svg
    {width}
    {height}
    role="slider"
    tabindex="0"
    aria-label="Songs in the library over time"
    aria-valuemin={0}
    aria-valuemax={points.length - 1}
    aria-valuenow={hover ?? 0}
    aria-valuetext={hp ? `${MONTHS[hp.m - 1]} ${hp.y}: ${hp.total} songs, ${hp.added} added` : undefined}
    onpointermove={move}
    onpointerleave={() => (hover = null)}
    onkeydown={key}
    onblur={() => (hover = null)}
  >
    <defs>
      <linearGradient id="{uid}-l" gradientUnits="userSpaceOnUse" x1={LEFT} x2={LEFT + plotW} y1="0" y2="0">{#each [1, 2, 3, 4, 5] as k (k)}<stop offset={(k - 1) / 4} style:stop-color="var(--energy-{k})" />{/each}</linearGradient>
      <linearGradient id="{uid}-a" x1="0" x2="0" y1="0" y2="1"><stop class="shade" offset="0" /><stop class="none" offset="1" /></linearGradient>
      <mask id="{uid}-m"><rect x="0" y="0" {width} {height} fill="url(#{uid}-a)" /></mask>
    </defs>
    {#each ticks as t (t)}
      <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={y(t)} y2={y(t)} />
      <text class="ytick" x={LEFT - 6} y={y(t)}>{t >= 10000 ? `${t / 1000}K` : t.toLocaleString()}</text>
    {/each}
    {#each years as p (p.i)}
      <text class="xtick" x={x(p.i)} y={height - 6}>{p.y}</text>
    {/each}
    <path class="area in-fade" style:--i={40} d={area} fill="url(#{uid}-l)" mask="url(#{uid}-m)" />
    {#each points as p, i (i)}
      {#if p.added}
        {@const h = Math.max(2, (p.added / most) * plotH * 0.3)}
        <rect class="month in-up" style:--i={(i / points.length) * 60} x={x(i) - Math.max(1, plotW / points.length / 2 - 0.5)} y={TOP + plotH - h} width={Math.max(2, plotW / points.length - 1)} height={h} fill="url(#{uid}-l)" />
      {/if}
    {/each}
    <path class="line in-line" pathLength="1" d={line} stroke="url(#{uid}-l)" />
    {#if hp && hover !== null}
      <line class="cross" x1={x(hover)} x2={x(hover)} y1={TOP} y2={TOP + plotH} />
      <circle class="dot" cx={x(hover)} cy={y(hp.total)} r="4.5" />
    {:else if points.length}
      <circle class="dot" cx={x(points.length - 1)} cy={y(points[points.length - 1].total)} r="4.5" />
    {/if}
  </svg>
  {#if hp && hover !== null}
    <div class="tip" style:left="{Math.min(width - 80, Math.max(80, x(hover)))}px" aria-hidden="true">
      <strong>{hp.total.toLocaleString()}</strong> songs
      <span>{MONTHS[hp.m - 1]} {hp.y} · +{hp.added.toLocaleString()} that month</span>
    </div>
  {/if}
</div>

<style>
  .growth {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
  }
  svg:focus-visible {
    outline: 2px solid var(--wave-low);
    outline-offset: 2px;
    border-radius: var(--radius-sm);
  }
  .grid {
    stroke: var(--border);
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
  .shade {
    stop-color: white;
    stop-opacity: 0.42;
  }
  .none {
    stop-color: white;
    stop-opacity: 0.02;
  }
  .month {
    opacity: 0.55;
  }
  .line {
    fill: none;
    stroke-width: 3;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  .cross {
    stroke: var(--faint);
    stroke-width: 1;
  }
  .dot {
    fill: var(--text);
    stroke: var(--bg);
    stroke-width: 2;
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
    z-index: 2;
  }
  .tip strong {
    font-size: var(--t-2);
  }
  .tip span {
    color: var(--muted);
    margin-left: var(--s-2);
  }
</style>
