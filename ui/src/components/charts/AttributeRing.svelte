<script lang="ts" module>
  import type { Dim } from '../../lib/space/dims.svelte'
  /** Colours of the groups; the names stand beside them, so colour never says it alone. */
  export const GROUP_COLOR: Record<Dim['group'], string> = { ear: 'var(--text)', facts: 'var(--series-1)', feel: 'var(--series-5)', sound: 'var(--series-3)', groove: 'var(--series-4)', bass: 'var(--series-7)', course: 'var(--series-2)' }
  export type Mark = { key: string; at: number | null; low: number; high: number }
  export type Tie = [string, string, number]
</script>

<script lang="ts">
  // Every attribute of the library in one ring (D-106). Bars show where some songs stand: outwards is
  // more than usual, inwards less. Lines inside join attributes that go together in this library.
  import { cubicOut } from 'svelte/easing'
  import { prefersReducedMotion, Tween } from 'svelte/motion'
  import { dim } from '../../lib/space/dims.svelte'

  let { marks, ties, chosen, label, onchoose }: { marks: Mark[]; ties: Tie[]; chosen: string | null; label: string; onchoose: (key: string | null) => void } = $props()

  const NAMES = 124 // room for the names around the ring
  const GAP = 1.6 // between two groups, in attributes
  let width = $state(0)
  let height = $state(0)
  let hover = $state<string | null>(null)
  const lit = $derived(hover ?? chosen)
  const R = $derived(Math.max(90, Math.min(width, height) / 2 - NAMES))
  const IN = $derived(R * 0.6)

  const spots = $derived.by(() => {
    const breaks = marks.filter((m, i) => i && dim(m.key).group !== dim(marks[i - 1].key).group).length + 1
    const step = (Math.PI * 2) / (marks.length + breaks * GAP)
    let a = -Math.PI / 2 + (GAP / 2) * step
    return marks.map((m, i) => {
      if (i && dim(m.key).group !== dim(marks[i - 1].key).group) a += GAP * step
      const from = a
      a += step
      return { ...m, d: dim(m.key), i, from, to: a, mid: (from + a) / 2 }
    })
  })
  const byKey = $derived(new Map(spots.map((s) => [s.key, s])))
  const groups = $derived([...new Set(spots.map((s) => s.d.group))].map((g) => {
    const own = spots.filter((s) => s.d.group === g)
    return { g, from: own[0].from, to: own.at(-1)!.to }
  }))

  // The bars grow and go over into other ones.
  const values = $derived(marks.map((m) => m.at ?? 0.5))
  const shown = Tween.of(() => values, {
    duration: () => (prefersReducedMotion.current ? 0 : 700),
    easing: cubicOut,
    interpolate: (a, b) => (t) => b.map((v, i) => (a[i] ?? 0.5) + (v - (a[i] ?? 0.5)) * t),
  })
  const p = (a: number, r: number) => `${(r * Math.cos(a)).toFixed(1)} ${(r * Math.sin(a)).toFixed(1)}`
  function wedge(from: number, to: number, r0: number, r1: number): string {
    const [lo, hi] = [Math.min(r0, r1), Math.max(r0, r1)]
    const big = to - from > Math.PI ? 1 : 0
    return `M${p(from, lo)}A${lo} ${lo} 0 ${big} 1 ${p(to, lo)}L${p(to, hi)}A${hi} ${hi} 0 ${big} 0 ${p(from, hi)}Z`
  }
  const level = (v: number) => IN + 8 + (R - IN - 14) * v
  const lines = $derived(
    ties.flatMap(([a, b, r]) => {
      const [x, y] = [byKey.get(a), byKey.get(b)]
      if (!x || !y) return []
      const on = lit === a || lit === b
      // Neighbours bow a little, opposite ones pass near the middle.
      const far = Math.abs(Math.sin((x.mid - y.mid) / 2))
      const mid = (x.mid + y.mid) / 2 + (Math.abs(x.mid - y.mid) > Math.PI ? Math.PI : 0)
      return [{ key: `${a} ${b}`, on, r, d: `M${p(x.mid, IN)}Q${p(mid, IN * (1 - far) * 0.8)} ${p(y.mid, IN)}` }]
    }).sort((a, b) => Number(a.on) - Number(b.on)),
  )
  const partners = $derived(new Set(ties.filter((t) => t[0] === lit || t[1] === lit).flatMap((t) => [t[0], t[1]])))

  function under(e: MouseEvent): string | null {
    const r = (e.currentTarget as Element).getBoundingClientRect()
    const [x, y] = [e.clientX - r.left - width / 2, e.clientY - r.top - height / 2]
    const far = Math.hypot(x, y)
    if (far < IN * 0.75 || far > R + NAMES) return null
    let a = Math.atan2(y, x)
    if (a < -Math.PI / 2) a += Math.PI * 2
    return spots.find((s) => a >= s.from && a < s.to)?.key ?? null
  }
</script>

<!-- The names, the numbers and every action are in the panel beside it too. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<div class={['ring', { hit: !!hover }]} bind:clientWidth={width} bind:clientHeight={height} role="img" aria-label={label} onpointermove={(e) => (hover = under(e))} onpointerleave={() => (hover = null)} onclick={(e) => onchoose(under(e))}>
  {#if width && marks.length}
    <svg {width} {height} viewBox="{-width / 2} {-height / 2} {width} {height}" aria-hidden="true">
      {#each lines as l (l.key)}
        <path class={['tie', { on: l.on, off: !!lit && !l.on, against: l.r < 0 }]} d={l.d} stroke-width={1 + (Math.abs(l.r) - 0.3) * 6} />
      {/each}
      <circle r={level(0)} class="edge" />
      <circle r={level(1)} class="edge" />
      {#each spots as s (s.key)}
        <path class={['bar', { off: !!lit && s.key !== lit && !partners.has(s.key) }]} style:--hue={GROUP_COLOR[s.d.group]} d={wedge(s.from + 0.008, s.to - 0.008, level(0.5), level(shown.current[s.i] ?? 0.5))} />
      {/each}
      <circle r={level(0.5)} class="usual" />
      {#each groups as g (g.g)}<path style:fill={GROUP_COLOR[g.g]} d={wedge(g.from + 0.008, g.to - 0.008, R + 1, R + 4)} />{/each}
      {#each spots as s (s.key)}
        {@const left = Math.cos(s.mid) < 0}
        <text class={{ on: s.key === lit, near: partners.has(s.key), off: !!lit && s.key !== lit && !partners.has(s.key) }} transform="rotate({((s.mid * 180) / Math.PI + (left ? 180 : 0)).toFixed(2)}) translate({(left ? -1 : 1) * (R + 12)} 0)" text-anchor={left ? 'end' : 'start'} dy="0.35em">{s.d.name}</text>
      {/each}
    </svg>
  {/if}
</div>

<style>
  .ring {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 0;
    overflow: hidden;
  }
  .hit {
    cursor: pointer;
  }
  svg {
    position: absolute;
    inset: 0;
  }
  path,
  text {
    transition: opacity var(--fast) var(--ease);
  }
  .tie {
    fill: none;
    stroke: var(--accent);
    stroke-linecap: round;
    opacity: 0.42;
  }
  .against {
    stroke: var(--series-2);
  }
  .tie.on {
    opacity: 1;
  }
  .tie.off {
    opacity: 0.07;
  }
  .edge,
  .usual {
    fill: none;
    stroke: var(--grid);
  }
  .usual {
    stroke: var(--muted);
    stroke-dasharray: 2 4;
  }
  .bar {
    fill: var(--hue);
  }
  .bar.off {
    opacity: 0.35;
  }
  text {
    fill: var(--muted);
    font-size: var(--t-1);
  }
  text.near {
    fill: var(--text);
  }
  text.on {
    fill: var(--text);
    font-weight: 700;
  }
  text.off {
    opacity: 0.45;
  }
</style>
