<script lang="ts">
  // The genre map (PLAN_GENRES.md 7.1): a zoomable sunburst. The centre is the library or
  // the genre zoomed into; the rings are the levels below; arc size = tracks in or below.
  // Colour follows the entity: each genre in the first ring keeps its slot (by id order),
  // genres further out are lighter steps of their first-ring genre. Tracks stored
  // directly on a genre show as a hatched remainder; "No genre" is a grey slice.
  import { genreState, seriesColor, type GenreNode, type GenreTree } from '../../lib/genres.svelte'

  let {
    tree,
    centre = null,
    onzoom,
    onselect,
    selected = null,
  }: {
    tree: GenreTree
    centre?: number | null
    onzoom: (id: number | null) => void
    onselect?: (id: number | null) => void
    selected?: number | null
  } = $props()

  const SIZE = 520
  const C = SIZE / 2
  const R0 = 74
  const RINGS = 3
  const W = (C - 8 - R0) / RINGS
  const GAP = 0.004 // radians of surface between arcs

  type Arc = {
    key: string
    id: number | null // null: remainder / no genre
    node: GenreNode | null
    depth: number
    a0: number
    a1: number
    color: string
    kind: 'genre' | 'rest' | 'none'
    n: number
    parent: GenreNode | null
  }

  const byId = $derived(tree === genreState.tree ? genreState.byId : new Map(tree.nodes.map((n) => [n.id, n])))
  const centreNode = $derived(centre === null ? null : (byId.get(centre) ?? null))

  function kids(ids: number[]): GenreNode[] {
    return ids
      .map((i) => byId.get(i))
      .filter((n): n is GenreNode => !!n && n.tracks > 0)
      .sort((a, b) => b.tracks - a.tracks || a.name.localeCompare(b.name))
  }

  const arcs = $derived.by(() => {
    const out: Arc[] = []
    const first = centreNode ? kids(centreNode.children) : kids(tree.nodes.filter((n) => !n.parents.length).map((n) => n.id))
    // Colour slots by entity (id order), not by size rank: a filter never repaints.
    const slots = new Map([...first].sort((a, b) => a.id - b.id).map((n, i) => [n.id, i]))
    const rest = centreNode ? centreNode.direct : tree.no_genre
    const sum = first.reduce((s, n) => s + n.tracks, 0) + rest
    if (!sum) return out
    const tint = (base: string, depth: number) =>
      depth === 1 ? base : `color-mix(in oklab, ${base} ${depth === 2 ? 70 : 50}%, var(--surface))`

    function place(nodes: GenreNode[], a0: number, a1: number, depth: number, base: string | null, parent: GenreNode | null, restN: number, total: number) {
      let a = a0
      const span = a1 - a0
      for (const n of nodes) {
        const b = a + (span * n.tracks) / total
        const color = base ?? seriesColor(slots.get(n.id) ?? 99)
        out.push({ key: `${parent?.id ?? 'c'}-${n.id}-${depth}-${a.toFixed(4)}`, id: n.id, node: n, depth, a0: a, a1: b, color: tint(color, depth), kind: 'genre', n: n.tracks, parent })
        if (depth < RINGS) {
          // Children share the arc with the tracks stored directly on this genre.
          // (Their sum can exceed this genre's count when a track sits in two children.)
          const ch = kids(n.children)
          const chSum = ch.reduce((s, c) => s + c.tracks, 0)
          const t = chSum + n.direct
          const split = t ? a + ((b - a) * chSum) / t : b
          if (ch.length) place(ch, a, split, depth + 1, color, n, 0, chSum)
          if (n.direct && ch.length) {
            const r0 = split
            out.push({ key: `rest-${n.id}-${depth}-${a.toFixed(4)}`, id: null, node: null, depth: depth + 1, a0: r0, a1: b, color: tint(color, depth + 1), kind: 'rest', n: n.direct, parent: n })
          }
        }
        a = b
      }
      if (restN > 0) {
        out.push({ key: `none-${depth}`, id: null, node: null, depth, a0: a, a1: a0 + span, color: 'var(--series-other)', kind: centreNode ? 'rest' : 'none', n: restN, parent: centreNode })
      }
    }
    place(first, 0, Math.PI * 2, 1, null, centreNode, rest, sum)
    return out
  })

  function polar(r: number, a: number): [number, number] {
    return [C + r * Math.sin(a), C - r * Math.cos(a)]
  }

  function arcPath(arc: Arc): string {
    const ri = R0 + (arc.depth - 1) * W + 1
    const ro = ri + W - 2
    let a0 = arc.a0 + GAP / 2
    let a1 = arc.a1 - GAP / 2
    if (a1 - a0 >= Math.PI * 2 - 0.01) {
      a0 = 0
      a1 = Math.PI * 2 - 0.0001
    }
    if (a1 <= a0) return ''
    const large = a1 - a0 > Math.PI ? 1 : 0
    const [x0, y0] = polar(ro, a0)
    const [x1, y1] = polar(ro, a1)
    const [x2, y2] = polar(ri, a1)
    const [x3, y3] = polar(ri, a0)
    return `M${x0},${y0} A${ro},${ro} 0 ${large} 1 ${x1},${y1} L${x2},${y2} A${ri},${ri} 0 ${large} 0 ${x3},${y3} Z`
  }

  // Names follow the ring (curved), shortened with "…" to fit the arc; on the lower half
  // the path runs the other way so the text is never upside down.
  const measureCtx = document.createElement('canvas').getContext('2d')
  const FONT = getComputedStyle(document.documentElement).getPropertyValue('--font') || 'system-ui, sans-serif'

  function fitText(text: string, px: number, max: number): string {
    if (!measureCtx) return text.length * px * 0.58 <= max ? text : ''
    measureCtx.font = `650 ${px}px ${FONT}`
    if (measureCtx.measureText(text).width <= max) return text
    let lo = 0
    let hi = text.length
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (measureCtx.measureText(text.slice(0, mid) + '…').width <= max) lo = mid
      else hi = mid - 1
    }
    return lo >= 3 ? text.slice(0, lo).trimEnd() + '…' : ''
  }

  type Label = { id: string; d: string; text: string; size: number; depth: number }

  function labelFor(arc: Arc): Label | null {
    if (!arc.node || arc.depth > 2) return null
    const size = arc.depth === 1 ? 11.5 : 10.5
    const r = R0 + (arc.depth - 0.5) * W - size * 0.35
    const span = arc.a1 - arc.a0 - GAP
    const text = fitText(arc.node.name, size, span * r - 8)
    if (!text) return null
    const mid = (arc.a0 + arc.a1) / 2
    const bottom = mid > Math.PI / 2 && mid < (Math.PI * 3) / 2
    const a0 = arc.a0 + GAP / 2
    const a1 = arc.a1 - GAP / 2
    const large = a1 - a0 > Math.PI ? 1 : 0
    const rr = bottom ? r + size * 0.7 : r
    const [x0, y0] = polar(rr, bottom ? a1 : a0)
    const [x1, y1] = polar(rr, bottom ? a0 : a1)
    return {
      id: `lbl-${arc.key.replace(/[^\w-]/g, '_')}`,
      d: `M${x0},${y0} A${rr},${rr} 0 ${large} ${bottom ? 0 : 1} ${x1},${y1}`,
      text,
      size,
      depth: arc.depth,
    }
  }

  const labels = $derived(arcs.map(labelFor).filter((l): l is Label => !!l))

  let hover = $state<Arc | null>(null)
  let tip = $state<{ x: number; y: number } | null>(null)
  let wrap: HTMLDivElement | undefined = $state()

  // A new centre: the pointer is over a different arc now.
  $effect(() => {
    void centre
    hover = null
    focusIdx = 0
  })

  const ring1 = $derived(arcs.filter((a) => a.depth === 1 && a.node))
  let focusIdx = $state(0)

  function move(e: PointerEvent, arc: Arc) {
    hover = arc
    const box = wrap?.getBoundingClientRect()
    if (box) tip = { x: e.clientX - box.left, y: e.clientY - box.top }
  }

  function activate(arc: Arc) {
    if (arc.node) {
      if (arc.node.children.some((c) => (byId.get(c)?.tracks ?? 0) > 0)) onzoom(arc.node.id)
      onselect?.(arc.node.id)
    }
  }

  function key(e: KeyboardEvent, i: number) {
    const n = ring1.length
    if (!n) return
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      e.preventDefault()
      focusIdx = (i + 1) % n
      ;(wrap?.querySelectorAll<SVGPathElement>('path.r1')[focusIdx])?.focus()
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      e.preventDefault()
      focusIdx = (i - 1 + n) % n
      ;(wrap?.querySelectorAll<SVGPathElement>('path.r1')[focusIdx])?.focus()
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      activate(ring1[i])
    } else if ((e.key === 'Backspace' || e.key === 'Escape') && centre !== null) {
      e.preventDefault()
      up()
    }
  }

  function up() {
    const p = centreNode?.parents[0]
    onzoom(p === undefined ? null : p)
  }

  function describe(arc: Arc): string {
    if (arc.kind === 'none') return `${arc.n.toLocaleString()} songs with no genre yet`
    if (arc.kind === 'rest') return `${arc.n.toLocaleString()} ${arc.parent?.name ?? ''} songs with no more specific genre`
    const n = arc.node!
    const also = n.parents.filter((p) => p !== arc.parent?.id).map((p) => byId.get(p)?.name).filter(Boolean)
    return `${n.name}: ${n.tracks.toLocaleString()} songs in or below, ${n.direct.toLocaleString()} directly${also.length ? ` · also under ${also.join(', ')}` : ''}`
  }

  const centreLabel = $derived(centreNode ? centreNode.name : 'Library')
  const centreCount = $derived(centreNode ? centreNode.tracks : tree.total)
</script>

<div class="sun" bind:this={wrap}>
  <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="group" aria-label={`Genre map: ${centreLabel}. Arrow keys move between genres, Enter zooms in, Backspace goes up.`}>
    <defs>
      <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="6" height="6" fill="var(--surface)" opacity="0.35"></rect>
        <line x1="0" y1="0" x2="0" y2="6" stroke="var(--surface)" stroke-width="2.5"></line>
      </pattern>
    </defs>
    <!-- centre: go up -->
    {#if centre !== null}
      <g
        class="centre up"
        role="button"
        tabindex="0"
        onclick={up}
        onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), up())}
      >
        {@render centreBody()}
        <text x={C} y={C + 32} text-anchor="middle" class="chint">↑ up</text>
      </g>
    {:else}
      <g class="centre">{@render centreBody()}</g>
    {/if}
    {#each arcs as arc (arc.key)}
      {#if arc.depth === 1 && arc.node}
        {@render ring1Arc(arc, ring1.indexOf(arc))}
      {:else}
        <path
          d={arcPath(arc)}
          fill={arc.color}
          class={['arc', { rest: arc.kind !== 'genre', sel: arc.id !== null && arc.id === selected }]}
          role="presentation"
          onpointermove={(e) => move(e, arc)}
          onpointerleave={() => (hover = null)}
          onclick={() => activate(arc)}
        ></path>
        {#if arc.kind === 'rest'}<path d={arcPath(arc)} fill="url(#hatch)" class="hatch" role="presentation"></path>{/if}
      {/if}
    {/each}
    {#each labels as l (l.id)}
      <path id={l.id} d={l.d} fill="none" stroke="none"></path>
      <text class={['lbl', `d${l.depth}`]} style:font-size={`${l.size}px`} aria-hidden="true" dy="0.35em">
        <textPath href={`#${l.id}`} startOffset="50%" text-anchor="middle">{l.text}</textPath>
      </text>
    {/each}
  </svg>
  {#if hover && tip}
    <div class="tip card" style:left={`${tip.x + 14}px`} style:top={`${tip.y + 10}px`} role="presentation">{describe(hover)}</div>
  {/if}
</div>

{#snippet centreBody()}
  <circle cx={C} cy={C} r={R0 - 4}></circle>
  <text x={C} y={C - 6} text-anchor="middle" class="cname">{centreLabel.length > 16 ? centreLabel.slice(0, 15) + '…' : centreLabel}</text>
  <text x={C} y={C + 14} text-anchor="middle" class="ccount">{centreCount.toLocaleString()} songs</text>
{/snippet}

{#snippet ring1Arc(arc: Arc, i: number)}
  <path
    d={arcPath(arc)}
    fill={arc.color}
    class={['arc', 'r1', { sel: arc.id === selected }]}
    role="button"
    tabindex={i === focusIdx ? 0 : -1}
    aria-label={describe(arc)}
    onpointermove={(e) => move(e, arc)}
    onpointerleave={() => (hover = null)}
    onfocus={() => {
      focusIdx = i
      onselect?.(arc.id)
    }}
    onclick={() => activate(arc)}
    onkeydown={(e) => key(e, i)}
  ></path>
{/snippet}


<style>
  .sun {
    position: relative;
    width: 100%;
    max-width: 560px;
  }
  svg {
    width: 100%;
    height: auto;
    display: block;
    overflow: visible;
  }
  .arc {
    stroke: var(--surface);
    stroke-width: 1.5;
    cursor: pointer;
    transition: opacity var(--fast);
  }
  .arc:hover,
  .arc:focus-visible {
    opacity: 0.82;
    outline: none;
  }
  .arc.r1:focus-visible {
    stroke: var(--text);
    stroke-width: 2.5;
  }
  .arc.sel {
    stroke: var(--text);
    stroke-width: 2;
  }
  .arc.rest {
    cursor: default;
  }
  .hatch {
    pointer-events: none;
  }
  .centre circle {
    fill: var(--surface-2);
    stroke: var(--border);
  }
  .centre.up {
    cursor: pointer;
  }
  .centre.up:hover circle,
  .centre.up:focus-visible circle {
    fill: var(--surface-3);
  }
  .centre:focus-visible {
    outline: none;
  }
  .cname {
    fill: var(--text);
    font-weight: 700;
    font-size: var(--t-3);
  }
  .ccount,
  .chint {
    fill: var(--muted);
    font-size: var(--t-2);
  }
  .lbl {
    fill: var(--on-series);
    font-weight: 700;
    pointer-events: none;
  }
  .lbl.d2 {
    fill: var(--text);
    stroke: var(--surface);
    stroke-width: 3px;
    stroke-linejoin: round;
    paint-order: stroke;
    font-weight: 600;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    padding: var(--s-3) var(--s-4);
    font-size: var(--t-1);
    max-width: 18rem;
    z-index: 5;
  }
</style>
