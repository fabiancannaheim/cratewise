<script lang="ts">
  // Two versions one below the other, the older one moved so that the same moments meet. Below:
  // where bass, mids and highs changed. A click plays both from there.
  import { duration } from '../lib/format'
  import { elapsed } from '../lib/together.svelte'
  import type { Compared, Note } from '../lib/versions.svelte'

  let { r, at, playing, notes, onplay, onseek }: { r: Compared; at: number; playing: boolean; notes: { note: Note; at: number }[]; onplay: (s: number) => void; onseek: (s: number) => void } = $props()

  const H = 40
  const total = $derived(r.new.seconds)
  const bar = (level: number, x: number, w: number) => (level > 0 ? `M${x.toFixed(2)} ${(H - (level / 100) * H).toFixed(1)}h${(w * 0.8).toFixed(2)}V${H}h${(-w * 0.8).toFixed(2)}z` : '')
  const fresh = $derived(r.new.drawn.map((l, i) => bar(l, i / 2, 0.5)).join(''))
  /** Only what is in the new one too: gaps show what was added. */
  const old = $derived(r.pieces.map((p) => {
    let d = ''
    for (let s = Math.ceil(p.from * 2) / 2; s < p.to; s += 0.5) d += bar(r.old!.drawn[Math.floor((s - p.shift) * 2)] ?? 0, s, 0.5)
    return d
  }).join(''))
  const BANDS = [{ id: 'highs', name: 'Highs' }, { id: 'mids', name: 'Mids' }, { id: 'bass', name: 'Bass' }] as const
  const pct = (s: number) => `${(100 * s) / total}%`

  let now = $state(0)
  $effect(() => {
    now = at
    if (!playing) return
    let raf = 0
    const draw = () => {
      now = at + (elapsed() ?? 0)
      raf = requestAnimationFrame(draw)
    }
    draw()
    return () => cancelAnimationFrame(raf)
  })
  function click(e: MouseEvent) {
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect()
    onplay(((e.clientX - box.left) / box.width) * total)
  }
  function keydown(e: KeyboardEvent) {
    const by = { ArrowRight: 5, ArrowLeft: -5, PageDown: 30, PageUp: -30 }[e.key]
    if (e.key === 'Enter' || e.key === ' ') onplay(at)
    else if (by || e.key === 'Home' || e.key === 'End') onseek(Math.max(0, Math.min(total - 2, by ? at + by : e.key === 'Home' ? 0 : total)))
    else return
    e.preventDefault()
  }
</script>

<div class="lanes">
  <div class="names" aria-hidden="true">
    <span class="wave">Newer</span>
    {#if r.old}<span class="wave">Older</span>{#each BANDS as b (b.id)}<span class="band">{b.name}</span>{/each}{/if}
  </div>
  <div class="area" role="slider" tabindex="0" aria-label="Moment in the track" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)} aria-valuetext={duration(now)} onclick={click} onkeydown={keydown}>
    <svg class="wave" viewBox="0 0 {total} {H}" preserveAspectRatio="none" aria-hidden="true"><path d={fresh} class="new" /></svg>
    {#if r.old}
      <svg class="wave" viewBox="0 0 {total} {H}" preserveAspectRatio="none" aria-hidden="true"><path d={old} class="old" /></svg>
      {#each BANDS as b (b.id)}
        <div class="band">
          {#each r.changes.filter((c) => c.band === b.id) as c (c.from)}<span class={c.db > 0 ? 'up' : 'down'} style:left={pct(c.from)} style:width={pct(c.to - c.from)}>{c.db > 0 ? '+' : '−'}</span>{/each}
        </div>
      {/each}
      {#each r.moved as m (`${m.at}${m.kind}`)}<i class="seam" style:left={pct(m.at)}></i>{/each}
    {/if}
    {#each notes as n (n.note.id)}{#if !n.note.done}<i class="note" style:left={pct(n.at)}></i>{/if}{/each}
    <i class="now" style:left={pct(now)}></i>
  </div>
</div>

<style>
  .lanes {
    display: grid;
    grid-template-columns: 4rem minmax(0, 1fr);
    gap: var(--s-4);
  }
  .names {
    color: var(--muted);
    font-size: var(--t-2);
  }
  .names span {
    display: flex;
    align-items: center;
  }
  .area {
    position: relative;
    overflow: hidden;
    border-radius: var(--radius-sm);
    background: var(--well);
    cursor: pointer;
  }
  .wave {
    display: block;
    width: 100%;
    height: 72px;
  }
  .band {
    position: relative;
    height: 22px;
  }
  .area .band {
    border-top: 1px solid var(--grid);
  }
  .new {
    fill: var(--accent);
  }
  .old {
    fill: var(--muted);
  }
  .band span {
    position: absolute;
    inset-block: 2px;
    overflow: hidden;
    border-radius: var(--radius-sm);
    text-align: center;
    font-size: var(--t-1);
    line-height: 17px;
    color: var(--text);
  }
  .band .up {
    background: color-mix(in srgb, var(--warn) 45%, var(--surface));
  }
  .band .down {
    background: color-mix(in srgb, var(--wave-low) 45%, var(--surface));
  }
  i {
    position: absolute;
    inset-block: 0;
    width: 2px;
    pointer-events: none;
  }
  .seam {
    background: repeating-linear-gradient(var(--text) 0 4px, transparent 4px 8px);
  }
  .note {
    bottom: auto;
    width: 10px;
    height: 10px;
    margin-left: -5px;
    border-radius: 0 0 var(--r-full) var(--r-full);
    background: var(--warn);
  }
  .now {
    background: var(--text);
  }
</style>
