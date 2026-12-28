<script lang="ts">
  // The genre tree as two rings: families inside, their genres outside, sized by the tracks
  // that match right now. The list beside it names the biggest ones. Click to filter.
  import ChartTip from './ChartTip.svelte'
  import { familyOf, familySlots, genreState, loadGenres, seriesColor, slotOf, type GenreNode } from '../../lib/genres.svelte'

  let {
    counts,
    selected = [],
    onpick,
    size = 220,
    rows = 7,
    focus = null,
    onfocus,
  }: {
    counts: Map<number, number>
    selected?: number[]
    onpick: (id: number) => void
    size?: number
    rows?: number
    /** The family another chart is pointing at, and the one this chart points at. */
    focus?: number | null
    onfocus?: (family: number | null) => void
  } = $props()

  $effect(() => void loadGenres())
  const uid = $props.id()
  function point(id: number | null, family?: number) {
    hover = id
    onfocus?.(id === null ? null : (family ?? familyOf(id, fam, byId)?.id ?? null))
  }

  type Arc = { key: string; id: number; name: string; n: number; d: string; color: string; family: number; tone: number; mid: number; out: boolean }
  const byId = $derived(genreState.byId)
  const fam = $derived(genreState.tree ? familySlots(genreState.tree, byId) : new Map<number, number>())
  const n = (g: GenreNode) => counts.get(g.id) ?? 0
  const c = $derived(size / 2)
  let hover = $state<number | null>(null)

  function arc(r0: number, r1: number, a0: number, a1: number): string {
    const pad = (r: number) => Math.min(1.1 / r, (a1 - a0) / 3)
    const p = (r: number, a: number) => `${c + r * Math.sin(a)},${c - r * Math.cos(a)}`
    const end = Math.min(a1, a0 + Math.PI * 2 - 0.002)
    const big = end - a0 > Math.PI ? 1 : 0
    return `M${p(r1, a0 + pad(r1))} A${r1},${r1} 0 ${big} 1 ${p(r1, end - pad(r1))} L${p(r0, end - pad(r0))} A${r0},${r0} 0 ${big} 0 ${p(r0, a0 + pad(r0))} Z`
  }

  const kids = (ids: number[]) =>
    ids
      .map((i) => byId.get(i))
      .filter((g): g is GenreNode => !!g && n(g) > 0)
      .sort((a, b) => n(b) - n(a) || a.name.localeCompare(b.name))

  const colour = (id: number) => {
    const s = slotOf(id, fam, byId)
    return s < 0 ? 'var(--series-other)' : seriesColor(s)
  }

  const arcs = $derived.by(() => {
    const out: Arc[] = []
    const tree = genreState.tree
    if (!tree) return out
    // A root that holds most of the library is skipped: its children are the families.
    const top = kids([...fam].filter(([, s]) => s >= 0).map(([id]) => id))
    const sum = top.reduce((s, g) => s + n(g), 0)
    let a = 0
    for (const g of top) {
      const b = a + (Math.PI * 2 * n(g)) / sum
      out.push({ key: `f${g.id}`, id: g.id, name: g.name, n: n(g), d: arc(c * 0.42, c * 0.66, a, b), color: colour(g.id), family: g.id, tone: 1, mid: (a + b) / 2, out: false })
      // The genres below share the family's arc; what sits directly on the family stays open.
      const below = kids(g.children)
      const total = Math.max(n(g), below.reduce((s, x) => s + n(x), 0))
      let x = a
      for (const [i, k] of below.entries()) {
        const y = x + ((b - a) * n(k)) / total
        out.push({ key: `${g.id}-${k.id}`, id: k.id, name: k.name, n: n(k), d: arc(c * 0.69, c - 1, x, y), color: colour(k.id), family: g.id, tone: 0.92 - 0.42 * (i / Math.max(3, below.length)), mid: (x + y) / 2, out: true })
        x = y
      }
      a = b
    }
    return out
  })

  // The names worth reading: the most specific genres with the most tracks.
  const list = $derived(
    [...counts.entries()]
      .map(([id, k]) => ({ g: byId.get(id), k }))
      .filter((x): x is { g: GenreNode; k: number } => !!x.g && x.k > 0 && (selected.includes(x.g.id) || !x.g.children.some((i) => counts.get(i))))
      .sort((a, b) => Number(selected.includes(b.g.id)) - Number(selected.includes(a.g.id)) || b.k - a.k)
      .slice(0, rows),
  )
  const most = $derived(Math.max(1, ...list.map((x) => x.k)))
  const hot = $derived(arcs.find((x) => x.id === hover))
  const colours = $derived([...new Set(arcs.map((x) => x.color))])
  /** What it is about steps out a little. */
  const step = (x: Arc) => {
    const by = hover !== null ? (x.id === hover ? 6 : x.family === hover ? 4 : 0) : focus !== null && x.family === focus ? 4 : 0
    return by ? `translate(${(by * Math.sin(x.mid)).toFixed(1)}px, ${(-by * Math.cos(x.mid)).toFixed(1)}px)` : undefined
  }
  const lit = (x: Arc) =>
    hover === null && focus !== null ? x.family === focus : hover !== null ? x.id === hover || x.family === hover : !selected.length || selected.includes(x.id) || selected.includes(x.family)
</script>

<div class="wrap">
  <div class="rings">
  <svg width={size} height={size} role="img" aria-label="Genres: {list.map((x) => `${x.g.name} ${x.k}`).join(', ')}">
    <defs>
      {#each colours as color, i (color)}
        <radialGradient id="{uid}-{i}" gradientUnits="userSpaceOnUse" cx={c} cy={c} r={c} style:--c={color}>
          <stop class="deep" offset="0.4" /><stop class="full" offset="0.66" /><stop class="deep" offset="0.69" /><stop class="high" offset="1" />
        </radialGradient>
      {/each}
    </defs>
    {#each arcs as x, i (x.key)}
      <!-- The list beside it does the same from the keyboard. -->
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <path
        d={x.d}
        class={['in-pop', { off: !lit(x) }]}
        style:--i={i * 2}
        style:transform={step(x)}
        style:fill-opacity={x.tone}
        fill="url(#{uid}-{colours.indexOf(x.color)})"
        onclick={() => onpick(x.id)}
        onpointerenter={() => point(x.id, x.family)}
        onpointerleave={() => point(null)}
      />
    {/each}
    <text x={c} y={c - 1} class="big">{(hot?.n ?? arcs.filter((x) => x.id === x.family).length).toLocaleString()}</text>
    <text x={c} y={c + 14}>{hot ? 'songs' : 'families'}</text>
  </svg>
  {#if hot}
    {@const r = hot.out ? c * 0.86 : c * 0.55}
    <ChartTip x={c + r * Math.sin(hot.mid)} y={c - r * Math.cos(hot.mid) - 14} width={size}><b>{hot.name}</b></ChartTip>
  {/if}
  </div>
  <ul>
    {#each list as { g, k }, i (g.id)}
      <li>
        <button
          aria-pressed={selected.includes(g.id)}
          class={{ on: selected.includes(g.id), hot: hover === g.id }}
          title={g.name}
          onclick={() => onpick(g.id)}
          onpointerenter={() => point(g.id)}
          onpointerleave={() => point(null)}
        >
          <span class="clip">{g.name}</span><span class="num">{k.toLocaleString()}</span>
          <i class="in-side" style:--i={i * 3} style:width="{(k / most) * 100}%" style:background={colour(g.id)}></i>
        </button>
      </li>
    {:else}
      <li class="none">{genreState.tree ? 'No genres here' : ''}</li>
    {/each}
  </ul>
</div>

<style>
  .wrap {
    display: flex;
    gap: var(--s-6);
    align-items: center;
    min-width: 0;
  }
  .rings {
    position: relative;
    flex: none;
  }
  svg {
    display: block;
    overflow: visible;
  }
  .deep {
    stop-color: color-mix(in oklab, var(--c) 74%, black);
  }
  .full {
    stop-color: var(--c);
  }
  .high {
    stop-color: color-mix(in oklab, var(--c) 82%, white);
  }
  path {
    cursor: pointer;
    transition:
      opacity var(--slow) var(--ease),
      transform var(--slow) var(--ease);
  }
  .off {
    opacity: 0.22;
  }
  text {
    fill: var(--muted);
    font-size: var(--t-2);
    text-anchor: middle;
    pointer-events: none;
  }
  .big {
    fill: var(--text);
    font-size: var(--t-4);
    font-weight: 700;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    flex: 1;
    min-width: 0;
  }
  button {
    position: relative;
    width: 100%;
    min-height: 28px;
    padding: 0 0 var(--s-2);
    justify-content: space-between;
    font-weight: 400;
    border: 0;
    background: none;
    border-radius: 0;
  }
  button:hover:not(:disabled),
  .hot {
    background: none;
    color: var(--chart-hot);
  }
  .on {
    font-weight: 600;
  }
  .on::before {
    content: '';
    position: absolute;
    left: calc(var(--s-4) * -1);
    top: 5px;
    bottom: 8px;
    width: 2px;
    background: var(--accent);
  }
  button .num {
    color: var(--muted);
  }
  i {
    position: absolute;
    left: 0;
    bottom: 2px;
    height: 3px;
    min-width: 3px;
    border-radius: var(--radius-sm);
    transition: width var(--slow) var(--ease);
  }
  .none {
    color: var(--faint);
  }
</style>
