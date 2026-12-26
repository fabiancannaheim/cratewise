<script lang="ts">
  // Set flow (U6, D-031): BPM and energy of your files along the playlist order, as two
  // small charts sharing one x-axis (never two y-scales in one chart). BPM dots wear
  // their key colour; a mark between two tracks whose keys don't mix harmonically.
  import { keyColor, keysMix, showKey } from '../../lib/keys'
  import { niceTicks } from '../../lib/charts'

  export type FlowPoint = {
    position: number
    label: string
    trackId: number | null
    bpm: number | null
    key: string | null
    energy: number | null
  }

  let { points, onpick }: { points: FlowPoint[]; onpick?: (p: FlowPoint) => void } = $props()

  let width = $state(800)
  let hover = $state<number | null>(null)
  const LEFT = 40
  const RIGHT = 10
  const BPM_H = 150
  const EN_H = 70
  const GAP = 28
  const AXIS = 20
  const H = BPM_H + GAP + EN_H + AXIS
  const plotW = $derived(Math.max(10, width - LEFT - RIGHT))
  const n = $derived(points.length)
  const x = (i: number) => LEFT + (n > 1 ? (plotW * i) / (n - 1) : plotW / 2)

  const bpms = $derived(points.map((p) => p.bpm).filter((b): b is number => b !== null))
  const lo = $derived(bpms.length ? Math.floor(Math.min(...bpms) / 2) * 2 - 2 : 110)
  const hi = $derived(bpms.length ? Math.ceil(Math.max(...bpms) / 2) * 2 + 2 : 140)
  const yB = (b: number) => 8 + (BPM_H - 16) * (1 - (b - lo) / Math.max(1, hi - lo))
  const yE = (e: number) => BPM_H + GAP + EN_H * (1 - e)
  const bpmTicks = $derived.by(() => {
    const step = niceTicks(hi - lo, 5)[1] || 5
    const out: number[] = []
    for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t)
    return out
  })

  // a line through the tracks you own, broken where one is missing
  function path(get: (p: FlowPoint) => number | null, y: (v: number) => number): string {
    let d = ''
    let pen = false
    points.forEach((p, i) => {
      const v = get(p)
      if (v === null) return void (pen = false)
      d += `${pen ? 'L' : 'M'}${x(i)},${y(v)}`
      pen = true
    })
    return d
  }
  const bpmLine = $derived(path((p) => p.bpm, yB))
  const enLine = $derived(path((p) => p.energy, yE))
  const enArea = $derived.by(() => {
    // wash under the energy line, per continuous run
    let d = ''
    let run: number[] = []
    const flush = () => {
      if (run.length > 1)
        d += `M${x(run[0])},${yE(0)} ${run.map((i) => `L${x(i)},${yE(points[i].energy!)}`).join(' ')} L${x(run[run.length - 1])},${yE(0)} Z `
      run = []
    }
    points.forEach((p, i) => (p.energy === null ? flush() : run.push(i)))
    flush()
    return d
  })

  // key clashes between two neighbouring tracks you both own (across a missing song
  // nobody knows yet how the mix will go)
  const clashes = $derived.by(() => {
    const out: { i: number; from: string; to: string }[] = []
    points.forEach((p, i) => {
      const prev = points[i - 1]?.key
      if (p.key && prev && !keysMix(prev, p.key)) out.push({ i, from: prev, to: p.key })
    })
    return out
  })
  const clashAt = $derived(new Map(clashes.map((c) => [c.i, c])))

  function move(e: PointerEvent) {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect()
    const f = (e.clientX - r.left - LEFT) / plotW
    hover = Math.max(0, Math.min(n - 1, Math.round(f * (n - 1))))
  }
  function key(e: KeyboardEvent) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      hover = Math.max(0, Math.min(n - 1, (hover ?? -1) + (e.key === 'ArrowRight' ? 1 : -1)))
    } else if (e.key === 'Enter' && hover !== null) onpick?.(points[hover])
  }
  const hp = $derived(hover !== null ? points[hover] : null)
  const xTicks = $derived.by(() => {
    const every = Math.max(1, Math.ceil((n * 28) / plotW))
    const nice = [1, 2, 5, 10, 20, 25, 50, 100].find((s) => s >= every) ?? every
    return points.map((p, i) => ({ i, pos: p.position + 1 })).filter((t) => t.pos === 1 || t.pos % nice === 0)
  })
</script>

<div class="flow" bind:clientWidth={width}>
  <svg
    {width}
    height={H}
    role="slider"
    tabindex="0"
    aria-label="Set flow: BPM and energy along the playlist"
    aria-valuemin={1}
    aria-valuemax={n}
    aria-valuenow={hp ? hp.position + 1 : 1}
    aria-valuetext={hp
      ? `${hp.position + 1}. ${hp.label}${hp.bpm ? `, ${Math.round(hp.bpm)} BPM` : ''}${hp.key ? `, key ${hp.key}` : ''}`
      : undefined}
    onpointermove={move}
    onpointerleave={() => (hover = null)}
    onclick={() => hover !== null && onpick?.(points[hover])}
    onkeydown={key}
    onblur={() => (hover = null)}
  >
    <!-- BPM -->
    {#each bpmTicks as t (t)}
      <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={yB(t)} y2={yB(t)} />
      <text class="ytick" x={LEFT - 6} y={yB(t)}>{t}</text>
    {/each}
    <text class="axis-name" x={LEFT} y={-2}>BPM</text>
    <path class="line" d={bpmLine} />
    {#each clashes as c (c.i)}
      <g class="clash">
        <line x1={(x(c.i) + x(c.i - 1)) / 2} x2={(x(c.i) + x(c.i - 1)) / 2} y1={BPM_H - 14} y2={BPM_H - 2} />
      </g>
    {/each}
    {#each points as p, i (p.position)}
      {#if p.bpm !== null}
        <circle
          class="dot"
          cx={x(i)}
          cy={yB(p.bpm)}
          r={hover === i ? 6 : n > 60 ? 3.5 : 4.5}
          style:fill={keyColor(p.key) ?? 'var(--muted)'}
        />
      {/if}
    {/each}

    <!-- energy -->
    <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={yE(0)} y2={yE(0)} />
    <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={yE(1)} y2={yE(1)} />
    <text class="ytick" x={LEFT - 6} y={yE(1)}>10</text>
    <text class="ytick" x={LEFT - 6} y={yE(0)}>0</text>
    <text class="axis-name" x={LEFT} y={BPM_H + GAP - 5}>Energy</text>
    <path class="area" d={enArea} />
    <path class="line en" d={enLine} />
    {#each points as p, i (p.position)}
      {#if p.energy !== null}
        <circle class="edot" cx={x(i)} cy={yE(p.energy)} r={hover === i ? 4.5 : 3} />
      {:else if p.trackId === null}
        <path class="gone" d="M{x(i) - 4},{yB((lo + hi) / 2) - 4}l8,8m0,-8l-8,8" />
      {/if}
    {/each}

    {#each xTicks as t (t.i)}
      <text class="xtick" x={x(t.i)} y={H - 5}>{t.pos}</text>
    {/each}
    {#if hover !== null}
      <line class="cross" x1={x(hover)} x2={x(hover)} y1={0} y2={BPM_H + GAP + EN_H} />
    {/if}
  </svg>
  {#if hp && hover !== null}
    <div class="tip" style:left="{Math.min(width - 130, Math.max(130, x(hover)))}px" aria-hidden="true">
      <div class="tip-title"><span class="muted">{hp.position + 1}.</span> {hp.label}</div>
      {#if hp.trackId === null}
        <div class="muted">Not in your library</div>
      {:else}
        <div>
          <strong>{hp.bpm !== null ? Math.round(hp.bpm) : '–'}</strong> BPM
          {#if hp.key}· <span class="k" style:color={keyColor(hp.key)}>{showKey(hp.key)}</span>{/if}
          {#if hp.energy !== null}· energy {(hp.energy * 10).toFixed(1)}{/if}
        </div>
        {#if clashAt.get(hover)}
          {@render clash(clashAt.get(hover)!)}
        {/if}
      {/if}
    </div>
  {/if}
  <p class="legend muted">
    Dots in key colours · <span class="clash-key"></span>
    {clashes.length ? `${clashes.length} key change${clashes.length === 1 ? '' : 's'} between neighbours that don't mix harmonically` : 'every key change between neighbours mixes harmonically'}
    {#if points.some((p) => p.trackId === null)}· × missing{/if}
    · click a track to play it
  </p>
</div>

{#snippet clash(c: { from: string; to: string })}
  <div class="warn">{showKey(c.from)} → {showKey(c.to)}: keys don't mix</div>
{/snippet}

<style>
  .gone {
    fill: none;
    stroke: var(--missing);
    stroke-width: 2;
    stroke-linecap: round;
  }
  .flow {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
    overflow: visible;
    cursor: pointer;
    margin-top: var(--s-5);
  }
  svg:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 4px;
    border-radius: var(--radius-sm);
  }
  .grid {
    stroke: var(--border);
  }
  .ytick,
  .xtick,
  .axis-name {
    fill: var(--faint);
    font-size: var(--t-1);
    font-variant-numeric: tabular-nums;
  }
  .axis-name {
    fill: var(--muted);
    font-weight: 500;
  }
  .ytick {
    text-anchor: end;
    dominant-baseline: middle;
  }
  .xtick {
    text-anchor: middle;
  }
  .line {
    fill: none;
    stroke: var(--faint);
    stroke-width: 2;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  .line.en {
    stroke: var(--wave-mid);
  }
  .area {
    fill: var(--wave-mid);
    opacity: 0.1;
  }
  .dot {
    stroke: var(--surface);
    stroke-width: 2;
    transition: r var(--fast) var(--ease);
  }
  .edot {
    fill: var(--wave-mid);
    stroke: var(--surface);
    stroke-width: 1.5;
  }
  .clash line {
    stroke: var(--warn);
    stroke-width: 3;
    stroke-linecap: round;
  }
  .cross {
    stroke: var(--faint);
    pointer-events: none;
  }
  .tip {
    position: absolute;
    top: 0;
    transform: translate(-50%, -100%);
    background: var(--surface-4);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: var(--s-2) var(--s-4);
    font-size: var(--t-1);
    pointer-events: none;
    z-index: 3;
    max-width: 320px;
  }
  .tip-title {
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .k {
    font-weight: 700;
  }
  .warn {
    color: var(--warn);
  }
  .legend {
    font-size: var(--t-2);
    margin: var(--s-3) 0 0;
  }
  .clash-key {
    display: inline-block;
    width: 14px;
    border-top: 3px solid var(--warn);
    vertical-align: middle;
    margin-right: var(--s-1);
  }
</style>
