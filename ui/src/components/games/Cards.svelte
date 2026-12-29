<script lang="ts">
  // A round as cards (D-120): everything side by side, like records on a table. Click a card to choose it.
  import { Check } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { titleOf, type RoundProps, type Song } from '../../lib/games'
  import PlayCover from '../PlayCover.svelte'
  import Waveform from '../Waveform.svelte'

  let { game, round, picked, borderline, onpick, hear }: RoundProps = $props()
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  const here = (s: Song) => player.track?.id === s.id
  const odd = $derived(game.kind === 'odd')
  const cards = $derived(odd ? round.songs.map((song) => ({ id: song.id, name: '', song })) : round.homes)
  function choose(id: number) {
    if (picked.includes(id)) onpick(picked.filter((p) => p !== id), borderline)
    else onpick(odd ? [id] : [...picked, id].slice(-2), borderline)
  }
</script>

{#snippet wave(s: Song, height: number)}
  <Waveform trackId={s.id} duration={s.duration_s ?? 0} position={here(s) ? player.time : null} getPosition={currentTime} animate={here(s) && player.playing} {height}
    onseek={(t) => (here(s) ? seek(t) : play(s, { startAt: t, list: () => undefined }))} />
{/snippet}

{#if !odd}
  {@const s = round.songs[0]}
  <section class="song" aria-label="The song">
    <PlayCover trackId={s.id} seed={s.artist} size={120} name={s.title} on={here(s) && player.playing} onclick={() => hear(s)} />
    <div>
      <b title={titleOf(s)}>{titleOf(s)}</b>
      <span class="muted">{s.artist ?? 'Unknown artist'}</span>
      {@render wave(s, 56)}
    </div>
  </section>
{/if}
<div class="cards" style:--n={cards.length}>
  {#each cards as c, i (c.id)}
    {@const on = picked.includes(c.id)}
    <section class={{ on }} aria-label={odd ? `Song ${i + 1}` : c.name} in:fly={{ y: 16, duration: calm ? 0 : 200, delay: calm ? 0 : i * 40 }}>
      {#if !odd}<h2>{c.name}</h2>{/if}
      <PlayCover trackId={c.song.id} seed={c.song.artist} size="fill" name={c.song.title} on={here(c.song) && player.playing} onclick={() => hear(c.song)} />
      <div class="text">
        <b title={titleOf(c.song)}>{titleOf(c.song)}</b>
        <span class="muted">{c.song.artist ?? 'Unknown artist'}</span>
        {@render wave(c.song, 40)}
      </div>
      <button class={['big', { chosen: on }]} aria-pressed={on} onclick={() => choose(c.id)}>
        {#if on}<Check size={18} />{/if}{odd ? 'Doesn’t belong' : 'Lives here'} <kbd>⇧{i + 1}</kbd>
      </button>
      {#if !odd && on}<button class={{ chosen: borderline }} aria-pressed={borderline} onclick={() => onpick(picked, !borderline)}>Only just <kbd>B</kbd></button>{/if}
    </section>
  {/each}
</div>

<style>
  .song {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: var(--s-6);
    align-items: center;
  }
  .song b {
    display: block;
    font-size: var(--t-5);
  }
  .song > div,
  .text {
    display: grid;
    gap: var(--s-2);
    min-width: 0;
  }
  b,
  .muted {
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow-wrap: anywhere;
  }
  .muted {
    -webkit-line-clamp: 1;
    line-clamp: 1;
  }
  .cards {
    display: grid;
    grid-template-columns: repeat(var(--n), minmax(0, 260px));
    justify-content: center;
    gap: var(--s-6);
  }
  .cards section {
    display: grid;
    align-content: start;
    gap: var(--s-4);
    padding: var(--s-5);
    border: 1px solid transparent;
    border-radius: var(--radius-lg);
    background: var(--surface);
    transition: border-color var(--fast) var(--ease), background var(--fast) var(--ease);
  }
  .cards section.on {
    border-color: var(--accent);
    background: var(--surface-2);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
    text-align: center;
  }
  .chosen {
    background: var(--accent);
    color: var(--accent-text);
  }
</style>
