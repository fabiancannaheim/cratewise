<script lang="ts">
  // The Camelot wheel: outer ring major (B), inner ring minor (A), laid out like a clock.
  // Each key has its colour (lib/keys.ts); neighbours on the wheel mix well and look alike.
  // With `counts`, every segment fills up from the inside with the number of tracks. Hovering
  // a key lifts the keys that mix with it.
  import { keyColor, keysMix, MUSICAL, showKey } from '../lib/keys'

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

  const c = $derived(size / 2)
  const rings = $derived({ B: [c * 0.69, c - 2], A: [c * 0.38, c * 0.67] } as const)
  const max = $derived(counts ? Math.max(1, ...Object.values(counts)) : 1)
  let hover = $state<string | null>(null)

  function polar(r: number, deg: number): [number, number] {
    const a = ((deg - 90) * Math.PI) / 180
    return [c + r * Math.cos(a), c + r * Math.sin(a)]
  }
  /** A ring segment for hour `n`, with a gap of constant width between neighbours. */
  function sector(n: number, r0: number, r1: number): string {
    const pad = (r: number) => ((1.25 / r) * 180) / Math.PI
    const [x0, y0] = polar(r1, n * 30 - 15 + pad(r1))
    const [x1, y1] = polar(r1, n * 30 + 15 - pad(r1))
    const [x2, y2] = polar(r0, n * 30 + 15 - pad(r0))
    const [x3, y3] = polar(r0, n * 30 - 15 + pad(r0))
    return `M${x0},${y0} A${r1},${r1} 0 0 1 ${x1},${y1} L${x2},${y2} A${r0},${r0} 0 0 0 ${x3},${y3} Z`
  }

  const segments = $derived(
    Array.from({ length: 12 }, (_, i) => i + 1).flatMap((n) =>
      (['B', 'A'] as const).map((ring) => {
        const code = `${n}${ring}`
        const [r0, r1] = rings[ring]
        const count = counts?.[code] ?? 0
        const share = counts ? Math.sqrt(count / max) : 1
        const [lx, ly] = polar((r0 + r1) / 2, n * 30)
        return {
          code, count, lx, ly,
          full: sector(n, r0, r1),
          fill: share > 0 ? sector(n, r0, r0 + (r1 - r0) * Math.max(0.08, share)) : '',
          dark: share > 0.62,
          color: keyColor(code) ?? 'var(--muted)',
        }
      }),
    ),
  )
  const small = $derived(size < 200)
  const dim = (code: string) =>
    hover ? !keysMix(hover, code) : selected.length > 0 && !selected.includes(code)
  const centre = $derived(hover ?? (selected.length === 1 ? selected[0] : null))
  const centreCount = $derived(
    centre ? (counts?.[centre] ?? 0) : selected.length ? selected.reduce((s, k) => s + (counts?.[k] ?? 0), 0) : 0,
  )
</script>

<svg width={size} height={size} viewBox="0 0 {size} {size}" role="group" aria-label="Camelot wheel">
  {#each segments as s (s.code)}
    <g
      class={{ seg: true, sel: selected.includes(s.code), dim: dim(s.code), pick: !!onpick }}
      role="button"
      tabindex="0"
      aria-pressed={selected.includes(s.code)}
      aria-label="{showKey(s.code)}{counts ? `, ${s.count} tracks` : ''}"
      onclick={() => onpick?.(s.code)}
      onpointerenter={() => (hover = s.code)}
      onpointerleave={() => (hover = null)}
      onfocus={() => (hover = s.code)}
      onblur={() => (hover = null)}
      onkeydown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          e.stopPropagation()
          onpick?.(s.code)
        }
      }}
      style:--k={s.color}
    >
      <path class="base" d={s.full} />
      {#if s.fill}<path class="fill" d={s.fill} />{/if}
      <path class="ring" d={s.full} />
      <text class={{ dark: s.dark, small }} x={s.lx} y={s.ly} dy="0.35em">{showKey(s.code)}</text>
    </g>
  {/each}
  <g class="centre" aria-hidden="true">
    {#if centre}
      <text class="big" x={c} y={c - 4} style:fill={keyColor(centre)}>{showKey(centre)}</text>
      <text x={c} y={c + 13}>{counts ? centreCount.toLocaleString() : MUSICAL[centre]}</text>
    {:else if selected.length && counts}
      <text class="big" x={c} y={c - 4}>{centreCount.toLocaleString()}</text>
      <text x={c} y={c + 13}>{selected.length} keys</text>
    {/if}
  </g>
</svg>

<style>
  svg {
    display: block;
    overflow: visible;
    flex: none;
  }
  .seg {
    outline: none;
    transition: opacity var(--fast) var(--ease);
  }
  .pick {
    cursor: pointer;
  }
  .base {
    fill: color-mix(in oklab, var(--k) 17%, var(--surface-2));
  }
  .fill {
    fill: var(--k);
  }
  .ring {
    fill: none;
    stroke: transparent;
    stroke-width: 2;
  }
  .sel .ring {
    stroke: var(--text);
  }
  .seg:focus-visible .ring {
    stroke: var(--accent);
    stroke-width: 3;
  }
  .dim {
    opacity: 0.55;
  }
  text {
    fill: var(--text);
    font-size: var(--t-2);
    font-weight: 600;
    text-anchor: middle;
    pointer-events: none;
  }
  .dark {
    fill: var(--on-series);
  }
  .centre text {
    fill: var(--muted);
    font-weight: 500;
  }
  .centre .big {
    fill: var(--text);
    font-size: var(--t-6);
    font-weight: 700;
  }
</style>
