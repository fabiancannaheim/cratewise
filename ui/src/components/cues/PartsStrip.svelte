<script lang="ts">
  // The parts of a song under its waveform (S1). A click plays from where a part starts.
  import { css, PARTS, type Part } from '../../lib/cues.svelte'
  import { duration as fmt } from '../../lib/format'

  let { parts, seconds, position, onplay }: { parts: Part[]; seconds: number; position: number; onplay: (ms: number) => void } = $props()

  const percent = (ms: number) => ms / 10 / seconds
  const inside = (p: Part) => position * 1000 >= p.start_ms && position * 1000 < p.end_ms
</script>

<div class="parts" role="group" aria-label="Parts of the song">
  {#each parts as p (p.start_ms)}
    {@const { name, color } = PARTS[p.kind]}
    <button
      class={{ now: inside(p) }}
      style:left="{percent(p.start_ms)}%"
      style:width="{percent(p.end_ms - p.start_ms)}%"
      style:--hue={css(color)}
      title="{name}: {p.bars} bars from {fmt(p.start_ms / 1000)}{p.bass ? '' : ', no bass'}"
      onclick={() => onplay(p.start_ms)}
    >
      <span class="name">{name}<span class="sr-only">{' '}{p.bars} bars, play from {fmt(p.start_ms / 1000)}</span></span>
      <span class="bars num" aria-hidden="true">{p.bars}</span>
    </button>
  {/each}
</div>

<style>
  .parts {
    position: relative;
    height: var(--control);
    margin-top: var(--s-2);
  }
  button {
    position: absolute;
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: var(--s-3);
    height: 100%;
    min-height: 0;
    min-width: 0;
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
  /* Too narrow for the word: the colour, the tooltip and the screen reader still say it. */
  @container (max-width: 34px) {
    .name,
    .bars {
      color: transparent;
    }
  }
  button:hover {
    background: color-mix(in srgb, var(--hue) 34%, var(--surface));
  }
  button:focus-visible {
    z-index: 1;
  }
  .now .name {
    font-weight: 700;
  }
  .bars {
    color: var(--muted);
  }
</style>
