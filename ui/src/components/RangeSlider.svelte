<script lang="ts">
  // From and to on one line: two ordinary sliders on top of each other, so the keyboard and
  // screen readers know them. 0-1 in twentieths; both ends mean "no limit".
  let { name, low, high, value, onchange }: { name: string; low: string; high: string; value: [number, number] | null; onchange: (v: [number, number] | null) => void } = $props()
  const STEP = 0.05
  const clean = (v: [number, number] | null): [number, number] => [Math.max(0, v?.[0] ?? 0), Math.min(1, v?.[1] ?? 1)]
  let now = $derived(clean(value))
  const text = (v: number) => `${Math.round(v * 100)} %`
  function slide(e: Event, end: 0 | 1) {
    const el = e.target as HTMLInputElement
    const v = Number(el.value)
    now = end ? [now[0], Math.max(now[0] + STEP, v)] : [Math.min(now[1] - STEP, v), now[1]]
    el.value = String(now[end])
  }
  function done() {
    const [a, b] = now
    onchange(a <= 0.001 && b >= 0.999 ? null : [a <= 0.001 ? -Infinity : a, b >= 0.999 ? Infinity : b])
  }
</script>

<div class={['range', { set: !!value }]} role="group" aria-label={name}>
  <span class="name">{name}</span><span class="num at">{value ? `${Math.round(now[0] * 100)}–${text(now[1])}` : ''}</span>
  <div class="line" style:--a="{now[0] * 100}%" style:--b="{now[1] * 100}%">
    <input type="range" min="0" max="1" step={STEP} value={now[0]} aria-label="{name} from" aria-valuetext={text(now[0])} oninput={(e) => slide(e, 0)} onchange={done} />
    <input type="range" min="0" max="1" step={STEP} value={now[1]} aria-label="{name} to" aria-valuetext={text(now[1])} oninput={(e) => slide(e, 1)} onchange={done} />
  </div>
  <span class="end">{low}</span><span class="end right">{high}</span>
</div>

<style>
  .range {
    display: grid;
    grid-template-columns: 1fr auto;
    column-gap: var(--s-4);
  }
  .name {
    font-weight: 500;
  }
  .set .name {
    font-weight: 600;
  }
  .at,
  .end {
    font-size: var(--t-2);
    color: var(--muted);
  }
  .right {
    text-align: right;
  }
  .line {
    --on: var(--border-strong);
    position: relative;
    grid-column: 1 / 3;
    height: var(--s-7);
    background:
      linear-gradient(to right, var(--chart-rest) var(--a), var(--on) var(--a) var(--b), var(--chart-rest) var(--b)) 0 50% / 100% 4px no-repeat;
  }
  .set .line {
    --on: var(--accent);
  }
  input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    min-height: 0;
    margin: 0;
    padding: 0;
    border: 0;
    background: none;
    appearance: none;
    pointer-events: none;
  }
  input::-webkit-slider-runnable-track {
    background: none;
  }
  input::-webkit-slider-thumb {
    appearance: none;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: var(--text);
    pointer-events: auto;
    cursor: ew-resize;
  }
  input:focus-visible {
    outline: none;
  }
  input:focus-visible::-webkit-slider-thumb {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
</style>
