<script lang="ts">
  // The Camelot wheel, laid out like a clock: major keys (B) in the outer ring, minor (A) in the
  // inner one, in the colours of the keys (lib/keys.ts). Around them a mark every 6 degrees, like on
  // a record: the longer the five of a key, the more songs, outwards for major and inwards for minor.
  // A frame moves to the key under the pointer and holds the keys that mix with it.
  import { untrack } from 'svelte'
  import { cubicOut } from 'svelte/easing'
  import { prefersReducedMotion, Tween } from 'svelte/motion'
  import { keyColor, keysMix, MUSICAL, showKey } from '../lib/keys'
  import { prefs } from '../lib/prefs.svelte'

  let {
    selected = [],
    counts = null,
    size = 240,
    grown = true,
    onpick,
  }: {
    selected?: string[]
    counts?: Record<string, number> | null
    size?: number
    /** False: the marks wait, to grow when the wheel is seen. */
    grown?: boolean
    onpick?: (code: string) => void
  } = $props()

  type Ring = 'A' | 'B'
  const HOURS = Array.from({ length: 12 }, (_, i) => i + 1)
  const KEYS = HOURS.flatMap((n) => (['B', 'A'] as const).map((ring) => ({ code: `${n}${ring}`, n, ring })))

  // From the middle: the readout, marks of the minor keys, their names, the major names, their marks.
  const c = $derived(size / 2)
  const roomy = $derived(size >= 250)
  // Minor names are the longest ("F#m") and stand where the ring is narrower.
  const band = $derived(roomy ? { B: Math.max(26, size * 0.094), A: Math.max(26, size * 0.094) } : { B: 24, A: 28 })
  const hole = $derived(c * (roomy ? 0.3 : 0.2))
  const ray = $derived((c - band.B - band.A - 7 - hole) / 2)
  const major = $derived(c - 1 - ray) // the outer edge of the names
  const minor = $derived(major - band.B - 1)

  const still = () => prefersReducedMotion.current
  const max = $derived(counts ? Math.max(1, ...Object.values(counts)) : 1)
  const shares = $derived(KEYS.map((k) => grown ? (counts?.[k.code] ?? 0) / max : 0))
  // The rays grow in, and move when the filters change.
  let first = untrack(() => !grown)
  const long = new Tween(KEYS.map(() => 0), { easing: cubicOut })
  $effect(() => {
    void long.set(shares, { duration: untrack(still) ? 0 : first ? 900 : 250 })
    if (grown) first = false
  })

  function at(r: number, deg: number): string {
    const a = ((deg - 90) * Math.PI) / 180
    return `${(c + r * Math.cos(a)).toFixed(2)},${(c + r * Math.sin(a)).toFixed(2)}`
  }
  /** A piece of a ring around hour `n`, with even gaps to its neighbours and round corners. */
  function piece(n: number, r0: number, r1: number, gap: number, round: number): string {
    const q = Math.min(round, (r1 - r0) / 2)
    const mid = n * 30
    const side = (r: number, by = 0) => 15 - (((gap / 2 + by) / r) * 180) / Math.PI
    const p = (r: number, s: 1 | -1, by = 0) => at(r, mid + s * side(r, by))
    return (
      `M${p(r1, -1, q)} A${r1},${r1} 0 0 1 ${p(r1, 1, q)} Q${p(r1, 1)} ${p(r1 - q, 1)}` +
      ` L${p(r0 + q, 1)} Q${p(r0, 1)} ${p(r0, 1, q)}` +
      ` A${r0},${r0} 0 0 0 ${p(r0, -1, q)} Q${p(r0, -1)} ${p(r0 + q, -1)} L${p(r1 - q, -1)} Q${p(r1, -1)} ${p(r1, -1, q)} Z`
    )
  }

  const cells = $derived(
    KEYS.map(({ code, n, ring }) => {
      const r1 = ring === 'B' ? major : minor
      const angle = ((n * 30 - 90) * Math.PI) / 180
      const middle = r1 - (roomy ? band[ring] / 2 : 12)
      return {
        code, n, ring,
        count: counts?.[code] ?? 0,
        x: c + middle * Math.cos(angle),
        y: c + middle * Math.sin(angle),
        name: piece(n, r1 - band[ring], r1, 1.5, 3),
        // Everything that belongs to the key, for the pointer.
        area: ring === 'B' ? piece(n, major - band.B - 0.5, c, 0, 0) : piece(n, hole, minor + 0.5, 0, 0),
        color: keyColor(code) ?? 'var(--muted)',
      }
    }),
  )
  /** Five lines side by side, all as long as the key has songs. None at all: five dots. */
  const wide = $derived({ B: Math.max(2.5, major * 0.036), A: Math.max(2, (minor - band.A) * 0.045) })
  function rays(i: number): string {
    const { n, ring } = KEYS[i]
    const w = wide[ring]
    const from = ring === 'B' ? major + 3 + w / 2 : minor - band.A - 3 - w / 2
    const to = from + (ring === 'B' ? 1 : -1) * Math.max(0.01, (long.current[i] ?? 0) * (ray - 3 - w))
    return [-12, -6, 0, 6, 12].map((d) => `M${at(from, n * 30 + d)} L${at(to, n * 30 + d)}`).join('')
  }

  // ---- which key it is about
  let hover = $state<string | null>(null)
  const about = $derived(hover ?? (selected.length === 1 ? selected[0] : null))
  const lit = (code: string) => (about ? keysMix(about, code) : !selected.length || selected.includes(code))
  const mixing = $derived(about ? KEYS.reduce((s, k) => s + (k.code !== about && keysMix(about, k.code) ? (counts?.[k.code] ?? 0) : 0), 0) : 0)
  const sum = $derived(KEYS.reduce((s, k) => s + (!selected.length || selected.includes(k.code) ? (counts?.[k.code] ?? 0) : 0), 0))
  const word = (n: number) => (n === 1 ? 'song' : 'songs')

  // The frame turns the short way round. When it appears, it is there at once.
  const turn = new Tween(0, { easing: cubicOut })
  let shown = false
  let ring = $state<Ring>('A')
  $effect(() => {
    const code = about
    untrack(() => {
      if (code) {
        const to = parseInt(code, 10) * 30
        const from = turn.target
        const by = ((((to - from) % 360) + 540) % 360) - 180
        void turn.set(from + by, { duration: shown && !still() ? 200 : 0 })
        ring = code.endsWith('B') ? 'B' : 'A'
      }
      shown = code !== null
    })
  })
  /** Around the key at twelve o'clock: its neighbours in the ring, and its partner in the other one. */
  const frame = $derived.by(() => {
    const [a0, a1, b0, b1] = [minor - band.A - 0.5, minor + 0.5, minor + 0.5, major + 0.5]
    const w = 45
    return ring === 'B'
      ? `M${at(b1, -w)} A${b1},${b1} 0 0 1 ${at(b1, w)} L${at(b0, w)} A${b0},${b0} 0 0 0 ${at(b0, 15)} L${at(a0, 15)} A${a0},${a0} 0 0 0 ${at(a0, -15)} L${at(b0, -15)} A${b0},${b0} 0 0 0 ${at(b0, -w)} Z`
      : `M${at(b1, -15)} A${b1},${b1} 0 0 1 ${at(b1, 15)} L${at(a1, 15)} A${a1},${a1} 0 0 1 ${at(a1, w)} L${at(a0, w)} A${a0},${a0} 0 0 0 ${at(a0, -w)} L${at(a1, -w)} A${a1},${a1} 0 0 1 ${at(a1, -15)} Z`
  })

  // ---- keyboard: one stop for the whole wheel, arrows go around it and between the rings
  let svg: SVGSVGElement
  let stop = $state('12B')
  const entry = $derived(selected.length && !selected.includes(stop) && hover === null ? selected[0] : stop)
  function keydown(e: KeyboardEvent, code: string) {
    if (e.ctrlKey || e.altKey || e.metaKey) return
    const n = parseInt(code, 10)
    const r = code.slice(-1)
    const to = {
      ArrowRight: `${(n % 12) + 1}${r}`,
      ArrowLeft: `${((n + 10) % 12) + 1}${r}`,
      ArrowUp: `${n}B`,
      ArrowDown: `${n}A`,
    }[e.key]
    if (to) svg.querySelector<SVGGElement>(`[data-key="${to}"]`)?.focus()
    else if (e.key === 'Enter' || e.key === ' ') onpick?.(code)
    else return
    e.preventDefault()
    e.stopPropagation()
  }
</script>

<svg bind:this={svg} width={size} height={size} viewBox="0 0 {size} {size}" role="group" aria-label="Camelot wheel" class={{ pick: onpick, small: !roomy }}>
  {#each cells as s, i (s.code)}
    {@const on = selected.includes(s.code)}
    <g
      class={['seg', { on, off: !lit(s.code), none: counts && !s.count }]}
      data-key={s.code}
      role="button"
      tabindex={entry === s.code ? 0 : -1}
      aria-pressed={on}
      aria-label="{showKey(s.code)}{counts ? `, ${s.count} ${word(s.count)}` : ''}"
      onclick={() => onpick?.(s.code)}
      onpointerenter={() => (hover = s.code)}
      onpointerleave={() => (hover = null)}
      onfocus={() => (hover = stop = s.code)}
      onblur={() => (hover = null)}
      onkeydown={(e) => keydown(e, s.code)}
      style:--k={s.color}
    >
      <path class="area" d={s.area} />
      {#if counts}<path class="ray" d={rays(i)} stroke-width={wide[s.ring]} />{/if}
      <path class="name" d={s.name} />
      <text x={s.x} y={s.y} dy="0.35em">{showKey(s.code)}</text>
    </g>
  {/each}
  <path class={['frame', { visible: about }]} d={frame} transform="rotate({turn.current} {c} {c})" aria-hidden="true" />
  <g class="centre" aria-hidden="true">
    {#if !roomy}
      {#if counts}<text class="all" x={c} y={c} dy="0.35em">{(about ? (counts[about] ?? 0) : sum).toLocaleString()}</text>{/if}
    {:else if about}
      {@const n = counts?.[about] ?? 0}
      <text class="big" x={c} y={c} dy={counts ? '-0.3em' : '0.05em'} style:--k={keyColor(about)}>{showKey(about)}</text>
      {#if counts}
        <text class="line" x={c} y={c} dy="0.95em">{n.toLocaleString()}{n < 1000 ? ` ${word(n)}` : ''}</text>
        <text class="line" x={c} y={c} dy="2.25em">+{mixing.toLocaleString()} mix</text>
      {:else}<text class="line" x={c} y={c} dy="1.5em">{prefs.keyNotation === 'musical' ? about : MUSICAL[about]}</text>{/if}
    {:else if counts}
      <text class="big all" x={c} y={c} dy="0.05em">{sum.toLocaleString()}</text>
      <text class="line" x={c} y={c} dy="1.4em">{selected.length ? `${selected.length} keys` : word(sum)}</text>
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
  }
  .pick .seg {
    cursor: pointer;
  }
  .area {
    fill: transparent;
  }
  .ray {
    fill: none;
    stroke: var(--k);
    stroke-linecap: round;
  }
  .none .ray {
    opacity: 0.45;
  }
  .name {
    fill: var(--k);
  }
  .ray,
  .name,
  .seg text {
    transition:
      fill var(--fast) var(--ease),
      opacity var(--fast) var(--ease);
  }
  text {
    font-size: var(--t-2);
    font-weight: 700;
    text-anchor: middle;
    pointer-events: none;
  }
  .seg text {
    fill: var(--on-series);
  }
  .small text {
    font-size: var(--t-1);
  }
  /* Not what it is about: the colour steps back, the name stays easy to read. */
  .off .name {
    fill: color-mix(in oklab, var(--k) 18%, var(--surface));
  }
  .off text,
  .centre .big {
    fill: color-mix(in oklab, var(--k) 88%, white);
  }
  :global([data-theme='light']) .off text,
  :global([data-theme='light']) .centre .big {
    fill: color-mix(in oklab, var(--k) 58%, black);
  }
  .off .ray {
    opacity: 0.3;
  }
  .seg:focus-visible .name {
    stroke: var(--accent);
    stroke-width: 3;
  }
  .frame {
    fill: none;
    stroke: var(--text);
    stroke-width: 2;
    stroke-linejoin: round;
    pointer-events: none;
    opacity: 0;
    transition: opacity var(--fast) var(--ease);
  }
  .frame.visible {
    opacity: 1;
  }
  .centre .big {
    font-size: var(--t-5);
  }
  .centre .line {
    fill: var(--muted);
    font-weight: 500;
  }
  .centre .all,
  :global([data-theme='light']) .centre .all {
    fill: var(--text);
  }
</style>
