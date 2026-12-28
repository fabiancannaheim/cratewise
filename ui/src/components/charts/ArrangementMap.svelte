<script lang="ts">
  // How songs are built, one below the other on the same scale of bars: the parts, and below them
  // when bass, mids and highs play. A click on a part plays from there.
  import { css, PARTS } from '../../lib/cues.svelte'
  import { duration } from '../../lib/format'
  import type { Arrangement } from '../../lib/reference.svelte'

  let { songs, onplay }: { songs: { name: string; built: Arrangement | null; error?: string | null }[]; onplay: (song: number, ms: number) => void } = $props()

  const BANDS = [
    { name: 'Bass', color: 'var(--wave-low)' },
    { name: 'Mids', color: 'var(--wave-mid)' },
    { name: 'Highs', color: 'var(--muted)' },
  ]
  const H = 14
  const longest = $derived(Math.max(32, ...songs.map((s) => s.built?.bars.length ?? 0)))
  const step = $derived(longest > 160 ? 32 : 16)
  const marks = $derived(Array.from({ length: Math.floor(longest / step) + 1 }, (_, i) => i * step))
  /** One shape per band: a column per bar, as high as the band is strong. */
  const shape = (bars: number[][], band: number) => bars.map((b, i) => (b[band] ? `M${i + 0.08} ${H}h.84v${((-b[band] / 9) * (H - 2)).toFixed(1)}h-.84z` : '')).join('')
  function placed(b: Arrangement) {
    let at = 0
    return b.parts.map((p) => ({ ...p, at: (at += p.bars) - p.bars }))
  }
</script>

<div class="map">
  <div class="scale" aria-hidden="true"><span></span><div>{#each marks as m (m)}<span class="num" style:left="{(m / longest) * 100}%">{m}</span>{/each}</div></div>
  {#each songs as s, n (n)}
    <div class="song" role="group" aria-label="Parts of {s.name}">
      <span class="name"><b>{s.name}</b><span class="muted num">{s.built?.bpm ? `${s.built.bars.length} bars, ${s.built.bpm.toFixed(1)} BPM` : ''}</span></span>
      <div class="lane">
        {#if s.error}<p class="tone-bad">{s.error}</p>
        {:else if !s.built}<p class="muted">Finding the beats…</p>
        {:else if !s.built.bars.length}<p class="muted">No clear beat found, so it can't be shown in bars.</p>
        {:else}
          {#each marks as m (m)}<i style:left="{(m / longest) * 100}%"></i>{/each}
          <div class="parts">
            {#each placed(s.built) as p (p.at)}
              {@const { name, color } = PARTS[p.kind]}
              <button style:left="{(p.at / longest) * 100}%" style:width="{(p.bars / longest) * 100}%" style:--hue={css(color)} title="{name}: {p.bars} bars from {duration(p.start_ms / 1000)}" onclick={() => onplay(n, p.start_ms)}>
                <span class="word">{name}<span class="sr-only">{' '}{p.bars} bars, play from {duration(p.start_ms / 1000)}</span></span><span class="word num muted" aria-hidden="true">{p.bars}</span>
              </button>
            {/each}
          </div>
          {#each BANDS as b, k (b.name)}
            <svg viewBox="0 0 {longest} {H}" preserveAspectRatio="none" aria-hidden="true"><path d={shape(s.built.bars, k)} fill={b.color} /></svg>
          {/each}
        {/if}
      </div>
    </div>
  {/each}
  <div class="legend"><span>Below the parts, bar by bar:</span>{#each BANDS as b (b.name)}<span><i style:background={b.color}></i> {b.name}</span>{/each}</div>
</div>

<style>
  .map {
    display: grid;
    gap: var(--s-6);
  }
  .song,
  .scale {
    display: grid;
    grid-template-columns: 11rem minmax(0, 1fr);
    gap: var(--s-5);
  }
  .scale {
    font-size: var(--t-1);
    color: var(--faint);
  }
  .scale div {
    position: relative;
    height: var(--s-6);
  }
  .scale .num {
    position: absolute;
  }
  .name {
    display: grid;
    align-content: start;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .name .muted {
    font-size: var(--t-2);
  }
  .lane {
    position: relative;
    min-width: 0;
  }
  .lane p {
    margin: 0;
  }
  .lane > i {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 1px;
    background: var(--grid);
  }
  .parts {
    position: relative;
    height: var(--control);
    margin-bottom: var(--s-2);
  }
  button {
    position: absolute;
    display: flex;
    justify-content: flex-start;
    gap: var(--s-3);
    height: 100%;
    min-width: 0;
    min-height: 0;
    padding: 0 0 0 var(--s-3);
    overflow: hidden;
    white-space: nowrap;
    font-size: var(--t-2);
    color: var(--text);
    background: color-mix(in srgb, var(--hue) 22%, var(--surface));
    border: 0;
    border-left: 3px solid var(--hue);
    border-radius: var(--radius-sm);
    container-type: inline-size;
  }
  button:hover {
    background: color-mix(in srgb, var(--hue) 34%, var(--surface));
  }
  button:focus-visible {
    z-index: 1;
  }
  /* Too narrow for the word: the colour, the tooltip and the screen reader still say it. */
  @container (max-width: 34px) {
    .word {
      color: transparent;
    }
  }
  svg {
    position: relative;
    display: block;
    width: 100%;
    height: 14px;
    margin-top: var(--s-1);
  }
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3) var(--s-6);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .legend span {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  .legend i {
    width: 10px;
    height: 10px;
    border-radius: var(--radius-sm);
  }
</style>
