<script lang="ts">
  // Camelot wheel: outer ring major (B), inner ring minor (A), laid out like a clock.
  // Used as a key picker (Library) and as a heatmap (Overview, with `counts`). Each key
  // has its colour (lib/keys.ts): neighbours on the wheel, which mix well, look alike.
  import { keyColor } from '../lib/keys'

  let {
    selected = [],
    counts = null,
    size = 240,
    onpick,
  }: {
    selected?: string[]
    counts?: Record<string, number> | null
    size?: number
    onpick?: (code: string) => void
  } = $props()

  const NAMES: Record<string, string> = {
    '1A': 'A♭m', '2A': 'E♭m', '3A': 'B♭m', '4A': 'Fm', '5A': 'Cm', '6A': 'Gm',
    '7A': 'Dm', '8A': 'Am', '9A': 'Em', '10A': 'Bm', '11A': 'F♯m', '12A': 'D♭m',
    '1B': 'B', '2B': 'F♯', '3B': 'D♭', '4B': 'A♭', '5B': 'E♭', '6B': 'B♭',
    '7B': 'F', '8B': 'C', '9B': 'G', '10B': 'D', '11B': 'A', '12B': 'E',
  } // prettier-ignore

  const c = 100
  const rings = { B: [70, 98], A: [42, 70] } as const
  const max = $derived(counts ? Math.max(1, ...Object.values(counts)) : 1)

  function polar(r: number, deg: number): [number, number] {
    const a = ((deg - 90) * Math.PI) / 180
    return [c + r * Math.cos(a), c + r * Math.sin(a)]
  }

  function sector(n: number, ring: 'A' | 'B'): string {
    const [r0, r1] = rings[ring]
    const a0 = n * 30 - 15
    const a1 = n * 30 + 15
    const [x0, y0] = polar(r1, a0)
    const [x1, y1] = polar(r1, a1)
    const [x2, y2] = polar(r0, a1)
    const [x3, y3] = polar(r0, a0)
    return `M${x0},${y0} A${r1},${r1} 0 0 1 ${x1},${y1} L${x2},${y2} A${r0},${r0} 0 0 0 ${x3},${y3} Z`
  }

  const segments = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].flatMap((n) =>
    (['B', 'A'] as const).map((ring) => {
      const code = `${n}${ring}`
      const [lx, ly] = polar((rings[ring][0] + rings[ring][1]) / 2, n * 30)
      return { code, ring, path: sector(n, ring), lx, ly, color: keyColor(code) ?? 'var(--accent)' }
    }),
  )
  let hover = $state<string | null>(null)
  const keyed = $derived(counts ? Object.values(counts).reduce((a, b) => a + b, 0) : 0)
  const withCounts = $derived(segments.map((s) => ({ ...s, n: counts?.[s.code] ?? 0 })))
</script>

<svg viewBox="0 0 200 200" width={size} height={size} role="group" aria-label="Camelot key wheel">
  {#each withCounts as s (s.code)}
    <!-- role is "button" whenever it is focusable -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <g
      class={['seg', { sel: selected.includes(s.code), clickable: !!onpick }]}
      style:--k={s.color}
      role={onpick ? 'button' : 'img'}
      tabindex={onpick ? 0 : undefined}
      aria-label="{s.code} {NAMES[s.code]}{counts ? `: ${s.n} tracks` : ''}"
      onclick={() => onpick?.(s.code)}
      onpointerenter={() => (hover = s.code)}
      onpointerleave={() => (hover = null)}
      onfocus={() => (hover = s.code)}
      onblur={() => (hover = null)}
      onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onpick?.(s.code))}
    >
      <title>{s.code} · {NAMES[s.code]}{counts ? ` · ${s.n.toLocaleString()} tracks` : ''}</title>
      <path class={{ heat: !!counts }} d={s.path} style={counts ? `fill-opacity: ${0.1 + (0.85 * s.n) / max}` : ''} />
      <text x={s.lx} y={s.ly - 2}>{s.code}</text>
      <text x={s.lx} y={s.ly + 7} class="name">{NAMES[s.code]}</text>
    </g>
  {/each}
  {#if counts}
    <g class="centre" aria-hidden="true">
      {#if hover}
        <text x={c} y={c - 9} class="c-code">{hover}</text>
        <text x={c} y={c + 3} class="c-sub">{NAMES[hover]} · {(counts[hover] ?? 0).toLocaleString()}</text>
        <text x={c} y={c + 13} class="c-sub">{keyed ? Math.round((100 * (counts[hover] ?? 0)) / keyed) : 0} %</text>
      {:else}
        <text x={c} y={c - 4} class="c-code">{keyed.toLocaleString()}</text>
        <text x={c} y={c + 8} class="c-sub">with a key</text>
      {/if}
    </g>
  {/if}
</svg>

<style>
  path {
    fill: var(--k);
    fill-opacity: 0.16;
    stroke: var(--bg);
    stroke-width: 1;
    transition: fill-opacity var(--fast) var(--ease);
  }
  .clickable {
    cursor: pointer;
  }
  .clickable:hover path {
    fill-opacity: 0.38;
  }
  .sel path,
  .sel:hover path {
    fill-opacity: 1;
  }
  .sel text {
    fill: #0b0e14;
  }
  text {
    fill: var(--text);
    font-size: 7.5px;
    text-anchor: middle;
    dominant-baseline: middle;
    pointer-events: none;
    font-weight: 600;
  }
  text.name {
    font-size: 6px;
    font-weight: 400;
    opacity: 0.8;
  }
  .centre text {
    fill: var(--text);
    text-anchor: middle;
    dominant-baseline: middle;
  }
  .c-code {
    font-size: 13px;
    font-weight: 680;
  }
  .centre .c-sub {
    font-size: 6.5px;
    fill: var(--muted);
  }
  g:focus-visible {
    outline: none;
  }
  g:focus-visible path {
    stroke: var(--accent);
    stroke-width: 2;
  }
</style>
