<script lang="ts">
  // The cues of a song as coloured marks on its waveform; put it in a box around the waveform.
  // `buttons`: also a row of small buttons to play from each one.
  import type { Snippet } from 'svelte'
  import { counts, css, cuesOf, LETTERS, type Cue } from '../../lib/cues.svelte'
  import { duration as clock } from '../../lib/format'

  let { trackId, duration, onplay, children }: {
    trackId: number
    duration: number
    onplay?: (seconds: number) => void
    children: Snippet
  } = $props()

  let cues = $state.raw<Cue[]>([])
  $effect(() => {
    const id = trackId
    cues = []
    if (!counts.of[id]) return
    cuesOf(id).then((c) => id === trackId && (cues = c)).catch(() => {})
  })
</script>

<div class="marks">
  {@render children()}
  {#if duration}
    {#each cues as c (`${c.kind}${c.slot}${c.time_ms}`)}
      <i class={{ point: c.kind === 'memory' }} style:left="{Math.min(100, c.time_ms / 10 / duration).toFixed(3)}%" style:background={css(c.color)}></i>
    {/each}
  {/if}
</div>
{#if onplay && cues.length}
  <div class="row" role="group" aria-label="Cues of this song">
    {#each cues as c (`${c.kind}${c.slot}${c.time_ms}`)}
      <button class="small" title="Play from {clock(c.time_ms / 1000)}" onclick={() => onplay(c.time_ms / 1000)}>
        <span class="dot" style:background={css(c.color)}></span>{[c.slot === null ? '' : LETTERS[c.slot], c.name || (c.slot === null ? clock(c.time_ms / 1000) : '')].filter(Boolean).join(' ')}
      </button>
    {/each}
  </div>
{/if}

<style>
  .marks {
    position: relative;
    flex: 1;
    min-width: 0;
  }
  i {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    margin-left: -1px;
    pointer-events: none;
  }
  i.point {
    bottom: auto;
    height: 8px;
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }
</style>
