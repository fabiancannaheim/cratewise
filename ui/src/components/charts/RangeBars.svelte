<script lang="ts">
  // A distribution you can select from: tempo, years, energy. The quiet bars are the whole
  // library, the bright ones what matches now. Drag to select a range, click a bar for one
  // value, click the selection to remove it. Keyboard: arrows move, Shift extends, Enter
  // selects, Delete clears.
  // `mirror` draws the bars around a middle line, so the tempo of a library looks like what
  // it is: a waveform.
  import type { Bin } from '../../lib/facets.svelte'
  import ChartTip from './ChartTip.svelte'

  let {
    data,
    selected = null,
    onselect,
    label,
    height = 120,
    mirror = false,
    color = () => 'var(--chart-now)',
    parts,
    thick,
    leds = false,
    name = String,
    every = 10,
    ticks,
  }: {
    data: Bin[]
    selected?: [number, number] | null
    onselect?: (r: [number, number] | null) => void
    label: string
    height?: number
    mirror?: boolean
    color?: (x: number) => string
    /** What a bar is made of, from its edge (top, or outside when mirrored) inwards. */
    parts?: (x: number) => { n: number; color: string }[]
    /** The widest a bar may get, in px. */
    thick?: number
    /** Like the level lamps of a mixer: rows of lamps, and the peak above them. */
    leds?: boolean
    /** How a value is written in the tooltip. */
    name?: (x: number) => string
    /** Axis label at every multiple of this. */
    every?: number
    ticks?: (x: number) => string
  } = $props()

  const AXIS = 18
  const LAMP = 8 // a lamp and the gap above it
  let width = $state(0)
  let el: HTMLDivElement
  let hover = $state<number | null>(null)
  let cursor = $state<number | null>(null)
  let drag = $state<{ from: number; to: number } | null>(null)

  const plot = $derived(height - AXIS)
  const band = $derived(data.length ? width / data.length : 0)
  const max = $derived(Math.max(1, ...data.map((d) => d.all)))
  // Square root: a few hundred tracks at 125 BPM must not flatten everything else.
  const size = (n: number) => {
    if (!n) return 0
    if (leds) return Math.max(1, Math.round((Math.sqrt(n / max) * (plot - 18)) / LAMP)) * LAMP - 2 // whole lamps
    return Math.max(2, Math.sqrt(n / max) * (plot - 6))
  }
  const gap = $derived(band > 7 ? 2 : band > 3 ? 1 : 0)
  const bar = $derived(Math.min(thick ?? (mirror ? 7 : 26), Math.max(1, band - gap)))
  const range = $derived.by(() => {
    if (drag) return [Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)].map((i) => data[i]?.x)
    return selected
  })
  const inside = (x: number) => !range || (x >= range[0] && x <= range[1])
  const shown = $derived(hover ?? cursor)

  function rect(i: number, n: number) {
    const h = size(n)
    return { x: i * band + (band - bar) / 2, y: mirror ? (plot - h) / 2 : plot - h, w: bar, h }
  }
  /** The bar's parts as nested rectangles: each covers what lies further in. */
  function layers(i: number) {
    const list = parts?.(data[i].x) ?? []
    const sum = list.reduce((s, p) => s + p.n, 0)
    const full = size(data[i].now)
    let left = sum
    return list.filter((p) => p.n).map((p) => {
      const h = (full * left) / sum
      left -= p.n
      return { h, y: mirror ? (plot - h) / 2 : plot - h, color: p.color }
    })
  }
  function at(e: PointerEvent) {
    const r = el.getBoundingClientRect()
    return Math.max(0, Math.min(data.length - 1, Math.floor((e.clientX - r.left) / band)))
  }
  function down(e: PointerEvent) {
    if (!onselect || e.button) return
    el.setPointerCapture(e.pointerId)
    drag = { from: at(e), to: at(e) }
  }
  function move(e: PointerEvent) {
    hover = at(e)
    if (drag) drag.to = hover
  }
  function up() {
    if (!drag) return
    const [a, b] = [Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)].map((i) => data[i].x)
    drag = null
    if (a === b && selected && a >= selected[0] && a <= selected[1]) onselect?.(null)
    else onselect?.([a, b])
  }
  let anchor = 0
  function keydown(e: KeyboardEvent) {
    const i = cursor ?? Math.max(0, data.findIndex((d) => d.now === Math.max(...data.map((x) => x.now))))
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      const to = Math.max(0, Math.min(data.length - 1, i + (cursor === null ? 0 : e.key === 'ArrowRight' ? 1 : -1)))
      if (!e.shiftKey) anchor = to
      cursor = to
      drag = e.shiftKey ? { from: anchor, to } : null
    } else if (e.key === 'Enter' && cursor !== null) {
      const d = drag ?? { from: cursor, to: cursor }
      drag = null
      onselect?.([data[Math.min(d.from, d.to)].x, data[Math.max(d.from, d.to)].x])
    } else if (e.key === 'Delete' || e.key === 'Backspace') onselect?.(null)
    else return
    e.preventDefault()
    e.stopPropagation()
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class={['bars', { pick: !!onselect }]}
  bind:this={el}
  bind:clientWidth={width}
  style:height="{height}px"
  role="group"
  tabindex="0"
  aria-label="{label}. {shown !== null && data[shown] ? `${name(data[shown].x)}: ${data[shown].now} songs` : 'Arrow keys to read, Enter to select'}"
  onpointerdown={down}
  onpointermove={move}
  onpointerup={up}
  onpointercancel={() => (drag = null)}
  onpointerleave={() => (hover = null)}
  onkeydown={keydown}
  onblur={() => ((cursor = null), (drag = null))}
>
  {#if width}
    <svg {width} {height} aria-hidden="true">
      {#if range}
        {@const a = Math.max(0, data.findIndex((d) => d.x >= range[0]))}
        {@const b = data.findLastIndex((d) => d.x <= range[1])}
        {#if b >= a}
          <rect class="range" x={a * band} y="0" width={(b - a + 1) * band} height={plot} rx="3" />
        {/if}
      {/if}
      {#each data as d, i (d.x)}
        {@const all = rect(i, d.all)}
        {@const now = rect(i, Math.min(d.now, d.all))}
        <rect class={['all', mirror ? 'in-mid' : 'in-up']} style:--i={i} x={all.x} y={all.y} width={all.w} height={all.h} rx={Math.min(3, bar / 2)} />
        <rect
          style:--i={i}
          class={['now', mirror ? 'in-mid' : 'in-up', { off: !inside(d.x), hot: shown === i }]}
          x={now.x}
          y={now.y}
          width={now.w}
          height={now.h}
          rx={Math.min(3, bar / 2)}
          style:fill={shown === i ? 'var(--chart-hot)' : color(d.x)}
        />
        {#if parts && shown !== i}
          {#each layers(i) as p, k (k)}
            <rect class={['part', mirror ? 'in-mid' : 'in-up', { off: !inside(d.x) }]} style:--i={i} x={now.x} y={p.y} width={now.w} height={p.h} rx={Math.min(3, bar / 2)} style:fill={p.color} />
          {/each}
        {/if}
        {#if leds && d.now}<rect class="cap in-fade" style:--i={i + 24} x={now.x} y={now.y - 2 * LAMP} width={now.w} height={LAMP - 2} rx="1" style:fill={color(d.x)} />{/if}
        {#if d.x % every === 0 && (ticks || ((i + 0.5) * band > 12 && (i + 0.5) * band < width - 12))}
          <text
            x={ticks && i === 0 ? 0 : ticks && i === data.length - 1 ? width : (i + 0.5) * band}
            y={height - 3}
            style:text-anchor={ticks && i === 0 ? 'start' : ticks && i === data.length - 1 ? 'end' : undefined}>{ticks ? ticks(d.x) : d.x}</text>
        {/if}
      {/each}
      {#if leds}<path class="gaps" d={Array.from({ length: Math.floor(plot / LAMP) }, (_, k) => `M0,${plot - 7 - k * LAMP}H${width}`).join('')} />{/if}
    </svg>
    {#if shown !== null && data[shown]}
      {@const d = data[shown]}
      <ChartTip x={(shown + 0.5) * band} y={drag ? 0 : -2} {width}>
        {#if drag && range}
          {@const n = data.filter((x) => inside(x.x)).reduce((s, x) => s + x.now, 0)}
          <b>{n.toLocaleString()}</b> {name(range[0])} to {name(range[1])}
        {:else}
          <b>{d.now.toLocaleString()}</b>{#if d.now !== d.all}{' '}of {d.all.toLocaleString()}{/if} · {name(d.x)}
        {/if}
      </ChartTip>
    {/if}
  {/if}
</div>

<style>
  .bars {
    position: relative;
    min-width: 0;
    touch-action: pan-y;
    user-select: none;
    border-radius: var(--radius-sm);
  }
  .pick {
    cursor: crosshair;
  }
  svg {
    display: block;
  }
  .all {
    fill: var(--chart-rest);
  }
  .now {
    transition:
      height var(--slow) var(--ease),
      y var(--slow) var(--ease),
      opacity var(--fast);
  }
  .part {
    transition: fill var(--slow) var(--ease);
  }
  .gaps {
    stroke: var(--bg);
    stroke-width: 2;
  }
  .off {
    opacity: 0.28;
  }
  .range {
    fill: var(--accent-soft);
    stroke: var(--accent);
    stroke-opacity: 0.6;
  }
  text {
    fill: var(--faint);
    font-size: var(--t-1);
    text-anchor: middle;
    font-variant-numeric: tabular-nums;
  }
</style>
