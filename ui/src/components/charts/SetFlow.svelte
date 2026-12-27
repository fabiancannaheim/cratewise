<script lang="ts" module>
  import type { MatchedItem } from '../../lib/api'

  export type FlowPoint = {
    position: number
    label: string
    trackId: number | null
    bpm: number | null
    key: string | null
    energy: number | null
  }

  /** The songs in this order, each with the values of your file. */
  export const flowOf = (items: MatchedItem[]): FlowPoint[] =>
    items.map((it, i) => {
      const t = it.match.status !== 'missing' ? it.match.track : null
      return {
        position: i,
        label: `${it.artist ?? '?'} – ${it.title ?? ''}`,
        trackId: t?.id ?? null,
        bpm: t?.bpm ?? null,
        key: t?.key_camelot ?? null,
        energy: t?.energy ?? null,
      }
    })
</script>

<script lang="ts">
  // Set flow (U6, U13): the playlist drawn like one long song. Three rows share one x-axis, one
  // column per song: energy as a mirrored wave, the keys with a mark where two neighbours clash,
  // the tempo as a line.
  import { niceTicks } from '../../lib/charts'
  import { keyColor, keysMix, showKey } from '../../lib/keys'
  import { player } from '../../lib/player.svelte'

  let { points, onpick }: { points: FlowPoint[]; onpick?: (p: FlowPoint) => void } = $props()

  let width = $state(800)
  let hover = $state<number | null>(null)
  const LEFT = 64
  const RIGHT = 40
  const EN = 76 // height of the energy wave
  const KEY = 26
  const BPM = 66
  const GAP = 14
  const keyY = EN + GAP
  const bpmY = keyY + KEY + GAP
  const H = bpmY + BPM + 24
  const n = $derived(points.length)
  const plotW = $derived(Math.max(10, width - LEFT - RIGHT))
  const band = $derived(plotW / Math.max(1, n))
  const x = (i: number) => LEFT + band * (i + 0.5)
  const bar = $derived(Math.min(48, Math.max(1, band - (band > 5 ? 2 : 0))))
  const wave = $derived(Math.min(22, bar))
  const enH = (e: number) => 6 + (EN - 6) * e

  const bpms = $derived(points.map((p) => p.bpm).filter((b): b is number => b !== null))
  const lo = $derived(bpms.length ? Math.floor(Math.min(...bpms) / 2) * 2 - 2 : 110)
  const hi = $derived(bpms.length ? Math.ceil(Math.max(...bpms) / 2) * 2 + 2 : 140)
  const y = (b: number) => bpmY + 6 + (BPM - 12) * (1 - (b - lo) / Math.max(1, hi - lo))
  const ticks = $derived.by(() => {
    const step = niceTicks(hi - lo, 3)[1] || 5
    const out: number[] = []
    for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t)
    return out
  })
  // a line through the songs you own, broken where one is missing
  const line = $derived.by(() => {
    let d = ''
    let pen = false
    points.forEach((p, i) => {
      if (p.bpm === null) return void (pen = false)
      d += `${pen ? 'L' : 'M'}${x(i)},${y(p.bpm)}`
      pen = true
    })
    return d
  })

  // Clashes between two neighbours you both own (across a missing song nobody knows yet how
  // the mix will go).
  const clashes = $derived.by(() => {
    const out: { i: number; from: string; to: string }[] = []
    points.forEach((p, i) => {
      const prev = points[i - 1]?.key
      if (p.key && prev && !keysMix(prev, p.key)) out.push({ i, from: prev, to: p.key })
    })
    return out
  })
  const clashAt = $derived(new Map(clashes.map((c) => [c.i, c])))
  const missing = $derived(points.filter((p) => p.trackId === null).length)
  const now = $derived(player.track ? points.findIndex((p) => p.trackId === player.track!.id) : -1)

  function move(e: PointerEvent) {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect()
    hover = Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left - LEFT) / band)))
  }
  function key(e: KeyboardEvent) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      hover = Math.max(0, Math.min(n - 1, (hover ?? -1) + (e.key === 'ArrowRight' ? 1 : -1)))
    } else if (e.key === 'Enter' && hover !== null) onpick?.(points[hover])
  }
  const hp = $derived(hover !== null ? points[hover] : null)
  const xTicks = $derived.by(() => {
    const every = Math.max(1, Math.ceil((n * 30) / plotW))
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
    aria-label="Set flow: energy, key and tempo along the playlist"
    aria-valuemin={1}
    aria-valuemax={n}
    aria-valuenow={hp ? hp.position + 1 : 1}
    aria-valuetext={hp
      ? `${hp.position + 1}. ${hp.label}${hp.bpm ? `, ${Math.round(hp.bpm)} BPM` : ''}${hp.key ? `, key ${showKey(hp.key)}` : ''}`
      : undefined}
    onpointermove={move}
    onpointerleave={() => (hover = null)}
    onclick={() => hover !== null && onpick?.(points[hover])}
    onkeydown={key}
    onblur={() => (hover = null)}
  >
    {#each [now, hover ?? -1] as i, k (k)}
      {#if i >= 0}<rect class={k ? 'over' : 'now'} x={LEFT + band * i} y={-6} width={Math.max(2, band)} height={H} rx="4" />{/if}
    {/each}

    <text class="name" x={0} y={EN / 2}>Energy</text>
    {#each points as p, i (p.position)}
      {#if p.energy !== null}
        {@const h = enH(p.energy)}
        <rect x={x(i) - wave / 2} y={(EN - h) / 2} width={wave} height={h} rx={Math.min(5, wave / 3)} style:fill="var(--energy-{Math.max(1, Math.ceil(p.energy * 5))})" />
      {:else if p.trackId === null}
        <path class="gone" d="M{x(i) - 4},{EN / 2 - 4}l8,8m0,-8l-8,8" />
      {/if}
    {/each}

    <text class="name" x={0} y={keyY + KEY / 2}>Key</text>
    {#each points as p, i (p.position)}
      {#if p.key}
        <rect class={['key', { solid: band < 36 }]} x={x(i) - bar / 2} y={band < 36 ? keyY + 8 : keyY} width={bar} height={band < 36 ? KEY - 16 : KEY} rx={Math.min(4, bar / 3)} style:--k={keyColor(p.key)} />
        {#if band >= 36}<text class="code" x={x(i)} y={keyY + KEY / 2} style:--k={keyColor(p.key)}>{showKey(p.key)}</text>{/if}
      {/if}
    {/each}
    {#each clashes as c (c.i)}
      <line class="clash" x1={LEFT + band * c.i} x2={LEFT + band * c.i} y1={keyY - 3} y2={keyY + KEY + 3} />
    {/each}

    <text class="name" x={0} y={bpmY + BPM / 2}>BPM</text>
    {#each ticks as t (t)}
      <line class="grid" x1={LEFT} x2={LEFT + plotW} y1={y(t)} y2={y(t)} />
      <text class="tick right" x={LEFT + plotW + 8} y={y(t)}>{t}</text>
    {/each}
    <path class="line" d={line} />
    {#if band > 7}
      {#each points as p, i (p.position)}
        {#if p.bpm !== null}<circle class="dot" cx={x(i)} cy={y(p.bpm)} r={hover === i ? 5.5 : 4} />{/if}
      {/each}
    {/if}
    {#each xTicks as t (t.i)}<text class="tick mid" x={x(t.i)} y={H - 12}>{t.pos}</text>{/each}
  </svg>
  {#if hp && hover !== null}
    <div class="tip" style:left="{Math.min(width - 150, Math.max(150, x(hover)))}px" aria-hidden="true">
      <div class="tip-title"><span class="muted">{hp.position + 1}.</span> {hp.label}</div>
      {#if hp.trackId === null}
        <div class="muted">Not in your library</div>
      {:else}
        <div>
          <strong>{hp.bpm !== null ? Math.round(hp.bpm) : '–'}</strong> BPM{hp.key ? `, key ${showKey(hp.key)}` : ''}{hp.energy !== null ? `, energy ${(hp.energy * 10).toFixed(1)}` : ''}
        </div>
        {@const c = clashAt.get(hover)}
        {#if c}<div class="tone-warn">{showKey(c.from)} to {showKey(c.to)}: the keys don't mix</div>{/if}
      {/if}
    </div>
  {/if}
  <p class="legend muted" style:padding-left="{LEFT}px">
    {#if clashes.length}<span class="mark"></span>{clashes.length === 1 ? 'Keys clash once' : `Keys clash ${clashes.length} times`} between two neighbours.{:else}No two neighbours clash in key.{/if}
    {#if missing}× {missing === 1 ? 'One song isn’t' : `${missing} songs aren’t`} in your library.{/if}
    {#if onpick}Click a song to play it.{/if}
  </p>
</div>

<style>
  .flow {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
    overflow: visible;
    cursor: pointer;
  }
  svg:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 6px;
    border-radius: var(--radius-sm);
  }
  .now {
    fill: var(--accent-soft);
  }
  .over {
    fill: var(--text);
    opacity: 0.08;
  }
  text {
    font-size: var(--t-1);
    font-variant-numeric: tabular-nums;
    dominant-baseline: central;
    fill: var(--faint);
  }
  .name {
    font-size: var(--t-2);
    fill: var(--muted);
  }
  .mid {
    text-anchor: middle;
  }
  .key {
    fill: color-mix(in oklab, var(--k) 18%, transparent);
  }
  .key.solid {
    fill: var(--k);
  }
  .code {
    font-weight: 700;
    text-anchor: middle;
    fill: color-mix(in oklab, var(--k) 88%, white);
  }
  :global([data-theme='light']) .code {
    fill: color-mix(in oklab, var(--k) 58%, black);
  }
  .clash {
    stroke: var(--warn);
    stroke-width: 3;
    stroke-linecap: round;
  }
  .grid {
    stroke: var(--border);
  }
  .line {
    fill: none;
    stroke: var(--muted);
    stroke-width: 2;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  .dot {
    fill: var(--text);
    stroke: var(--bg);
    stroke-width: 2;
  }
  .gone {
    fill: none;
    stroke: var(--missing);
    stroke-width: 2;
    stroke-linecap: round;
  }
  .tip {
    position: absolute;
    top: calc(-1 * var(--s-4));
    z-index: 3;
    max-width: 320px;
    padding: var(--s-3) var(--s-4);
    transform: translate(-50%, -100%);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
    background: var(--surface-3);
    box-shadow: var(--shadow);
    font-size: var(--t-2);
    pointer-events: none;
  }
  .tip-title {
    overflow: hidden;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .legend {
    margin: 0;
    font-size: var(--t-2);
  }
  .mark {
    display: inline-block;
    height: 14px;
    margin-right: var(--s-3);
    border-left: 3px solid var(--warn);
    vertical-align: -2px;
  }
</style>
