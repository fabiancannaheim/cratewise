<script lang="ts">
  // Where each kind of music sits in tempo: one hill per genre family, over the same BPM
  // axis. The hills show where a family's tracks are, not how many there are; the number at
  // the end does. A click opens those tracks.
  import { familyOf, familySlots, genreState, seriesColor } from '../../lib/genres.svelte'
  import { href } from '../../lib/router.svelte'

  let {
    data,
    rows = 7,
    focus = null,
    onfocus,
  }: {
    data: [number, number, number][]
    rows?: number
    /** The family another chart is pointing at, and the one this chart points at. */
    focus?: number | null
    onfocus?: (family: number | null) => void
  } = $props()
  const uid = $props.id()

  const SOFT = 1.6 // BPM: how far a track's tempo spreads
  let width = $state(0)

  const families = $derived.by(() => {
    const tree = genreState.tree
    if (!tree) return []
    const slots = familySlots(tree, genreState.byId)
    const out = new Map<number, { id: number; name: string; color: string; n: number; bpm: Map<number, number> }>()
    for (const [genre, bpm, n] of data) {
      const f = familyOf(genre, slots, genreState.byId)
      if (!f) continue
      const x = out.get(f.id) ?? { id: f.id, name: f.name, color: seriesColor(slots.get(f.id)!), n: 0, bpm: new Map() }
      x.n += n
      x.bpm.set(bpm, (x.bpm.get(bpm) ?? 0) + n)
      out.set(f.id, x)
    }
    return [...out.values()]
      .sort((a, b) => b.n - a.n || a.name.localeCompare(b.name))
      .slice(0, rows)
      .map((f) => ({ ...f, middle: middle(f.bpm, f.n) }))
      .sort((a, b) => a.middle - b.middle)
  })
  function middle(bpm: Map<number, number>, n: number): number {
    let sum = 0
    for (const [b, k] of [...bpm].sort((a, c) => a[0] - c[0])) if ((sum += k) >= n / 2) return b
    return 0
  }
  const lo = $derived(Math.min(...families.flatMap((f) => [...f.bpm.keys()])) - 4)
  const hi = $derived(Math.max(...families.flatMap((f) => [...f.bpm.keys()])) + 4)
  const x = (b: number) => ((b - lo) / (hi - lo)) * width
  const ticks = $derived(Array.from({ length: 30 }, (_, i) => i * 10).filter((t) => t >= lo + 2 && t <= hi - 2 && (hi - lo < width / 5 || t % 20 === 0)))

  function hill(bpm: Map<number, number>, h: number): string {
    const pts: [number, number][] = []
    for (let b = lo; b <= hi; b += 0.5) {
      let v = 0
      for (const [at, n] of bpm) v += n * Math.exp(-((b - at) ** 2) / (2 * SOFT * SOFT))
      pts.push([x(b), v])
    }
    const top = Math.max(...pts.map((p) => p[1]))
    return pts.map(([a, v], i) => `${i ? 'L' : 'M'}${a.toFixed(1)},${(h - (v / top) * (h - 3)).toFixed(1)}`).join('')
  }
</script>

{#if families.length}
  <ul>
    {#each families as f, i (f.id)}
      <li class={{ off: focus !== null && focus !== f.id }}>
        <a
          href={href('library', { genre: f.id })}
          class={{ on: focus === f.id }}
          style:--c={f.color}
          style:--beat="{60 / (f.middle || 120)}s"
          onpointerenter={() => onfocus?.(f.id)}
          onpointerleave={() => onfocus?.(null)}
        >
          <span class="clip name">{f.name}</span>
          <span class="hill" bind:clientWidth={width}>
            {#if width}
              {@const d = hill(f.bpm, 62)}
              <svg {width} height="62" aria-hidden="true">
                <defs>
                  <linearGradient id="{uid}-{i}" x1="0" x2="0" y1="0" y2="1"><stop class="top" offset="0" /><stop class="foot" offset="1" /></linearGradient>
                </defs>
                {#each ticks as t (t)}<line x1={x(t)} x2={x(t)} y1="16" y2="62" />{/each}
                <g class="in-up" style:--i={i * 6}>
                  <g class="mass">
                    <path class="ground" d="{d}L{width},62L0,62Z" />
                    <path class="fill" d="{d}L{width},62L0,62Z" fill="url(#{uid}-{i})" />
                    <path class="edge" {d} />
                  </g>
                </g>
              </svg>
            {/if}
          </span>
          <span class="num"><b>{f.middle}</b><span class="sr-only"> BPM in the middle,</span></span>
          <span class="num muted">{f.n.toLocaleString()}<span class="sr-only"> songs</span></span>
        </a>
      </li>
    {/each}
  </ul>
  <div class="axis" aria-hidden="true">
    <span></span>
    <span class="scale">{#each ticks as t (t)}<i style:left="{x(t)}px">{t}</i>{/each}</span>
    <span class="num">BPM</span><span class="num">Songs</span>
  </div>
{:else}<p class="muted">No genres with a tempo yet.</p>{/if}

<style>
  ul {
    margin: 0;
    padding: var(--s-6) 0 0; /* room for the top hill */
    list-style: none;
  }
  a,
  .axis {
    display: grid;
    grid-template-columns: minmax(90px, 150px) minmax(0, 1fr) 44px 48px;
    align-items: end;
    gap: 0 var(--s-5);
  }
  a {
    grid-auto-rows: 40px;
    height: 40px;
    color: var(--text);
    text-decoration: none;
  }
  .name {
    line-height: 1.2;
  }
  .hill {
    height: 62px; /* higher than its row: the hills overlap */
  }
  li {
    transition: opacity var(--slow) var(--ease);
  }
  .off {
    opacity: 0.3;
  }
  .top {
    stop-color: color-mix(in oklab, var(--c) 88%, white);
    stop-opacity: 0.85;
  }
  .foot {
    stop-color: var(--c);
    stop-opacity: 0.08;
  }
  .ground {
    fill: var(--bg);
  }
  .mass {
    transform-box: fill-box;
    transform-origin: 50% 100%;
  }
  /* The hill beats in the tempo most of its songs have. */
  @media (prefers-reduced-motion: no-preference) {
    a:hover .mass,
    a:focus-visible .mass,
    .on .mass {
      animation: beat var(--beat) var(--ease) infinite;
    }
  }
  @keyframes beat {
    from {
      transform: scaleY(1.14);
    }
  }
  svg {
    display: block;
    overflow: visible;
  }
  line {
    stroke: var(--grid);
  }
  .edge {
    fill: none;
    stroke: var(--c);
    stroke-width: 2;
    stroke-linejoin: round;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    line-height: 1.2;
  }
  b {
    font-weight: 600;
  }
  .axis {
    margin-top: var(--s-3);
    font-size: var(--t-1);
    color: var(--faint);
  }
  .scale {
    position: relative;
    height: 1.4em;
  }
  .scale i {
    position: absolute;
    transform: translateX(-50%);
    font-style: normal;
    font-variant-numeric: tabular-nums;
  }
</style>
