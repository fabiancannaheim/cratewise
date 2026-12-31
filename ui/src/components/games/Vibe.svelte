<script lang="ts">
  // One round of "Collect the vibe" (D-140): six songs. Tap the ones that have the feeling of the song you started from.
  import { Check, Plus } from '@lucide/svelte'
  import { player } from '../../lib/player.svelte'
  import { titleOf, type Round, type Song } from '../../lib/games'
  import PlayCover from '../PlayCover.svelte'

  let { seed, round, picked, hear, onpick }: { seed: Song; round: Round; picked: number[]; hear: (s: Song) => void; onpick: (ids: number[]) => void } = $props()
  const on = (s: Song) => player.track?.id === s.id && player.playing
  const flip = (id: number) => onpick(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id])
</script>

<div class="seed">
  <PlayCover trackId={seed.id} seed={seed.artist} size={56} always name={titleOf(seed)} on={on(seed)} onclick={() => hear(seed)} />
  <div class="who"><span class="muted small">You started from</span><b title={titleOf(seed)}>{titleOf(seed)}</b></div>
</div>
<ul>
  {#each round.songs as s, i (s.id)}
    {@const took = picked.includes(s.id)}
    <li class={{ took }}>
      <PlayCover trackId={s.id} seed={s.artist} size="fill" always name={titleOf(s)} on={on(s)} onclick={() => hear(s)} />
      <div class="who two"><b title={titleOf(s)}>{titleOf(s)}</b><span class="muted small">{s.artist ?? 'Unknown artist'}</span></div>
      <button aria-pressed={took} class={{ chosen: took }} onclick={() => flip(s.id)}>{#if took}<Check size={16} />{:else}<Plus size={16} />{/if} Same feeling<span class="sr-only">: {titleOf(s)}</span> <kbd>⇧{i + 1}</kbd></button>
    </li>
  {/each}
</ul>

<style>
  .small { font-size: var(--t-2); }
  .seed {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: var(--s-4);
  }
  ul {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: var(--s-5);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    align-content: start;
    gap: var(--s-3);
    min-width: 0;
  }
  li > button {
    justify-content: center;
    width: 100%;
  }
  .took > .chosen {
    background: var(--accent);
    color: var(--accent-text);
  }
  .took > :global(button:first-child) {
    outline: 3px solid var(--accent);
    outline-offset: 2px;
  }
  .who {
    display: grid;
    min-width: 0;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* Two lines, always: the mix tells versions apart, and the buttons stay level. */
  .two b {
    display: -webkit-box;
    min-height: 2lh;
    white-space: normal;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }
  @media (max-width: 1300px) {
    ul {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
    li {
      grid-template-columns: 96px minmax(0, 1fr);
      align-items: center;
    }
    li button {
      grid-column: 1 / -1;
    }
  }
</style>
