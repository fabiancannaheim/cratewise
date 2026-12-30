<script lang="ts">
  // One round of "Can you tell them apart?" (D-131): a song without its name between two genres. It goes where you say.
  import { Music } from '@lucide/svelte'
  import { familySlots, genreState, seriesColor, slotOf } from '../../lib/genres.svelte'
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import type { Round, Song } from '../../lib/games'
  import Waveform from '../Waveform.svelte'

  let { round, gone, busy, hear, onchoose }: {
    round: Round
    /** Where the song is flying to: a genre of the pair, or null. */
    gone: number | null
    busy: boolean
    hear: (s: Song) => void
    onchoose: (genre: number) => void
  } = $props()

  const song = $derived(round.songs[0])
  const on = $derived(player.track?.id === song.id)
  const slots = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const colour = (id: number) => (genreState.byId.has(id) ? seriesColor(slotOf(id, slots, genreState.byId)) : 'var(--series-other)')
</script>

<div class="arena">
  {#each round.pair ?? [] as g, i (g.id)}
    <button class={['side', i ? 'right' : 'left', { on: gone === g.id }]} style:--c={colour(g.id)} disabled={busy} onclick={() => onchoose(g.id)}>
      <span class="word">{g.name}</span><kbd>{i ? '→' : '←'}</kbd>
    </button>
  {/each}
  <button class={['song', { playing: on && player.playing, left: gone !== null && gone === round.pair?.[0].id, right: gone !== null && gone === round.pair?.[1].id }]} aria-label="{song.title}: {on && player.playing ? 'pause' : 'play'}" onclick={() => hear(song)}><Music size={32} /></button>
</div>
<section class="now" aria-label="Playing">
  <Waveform trackId={song.id} duration={song.duration_s ?? 0} position={on ? player.time : null} getPosition={currentTime} animate={on && player.playing} height={56}
    onseek={(t) => (on ? seek(t) : play(song, { startAt: t, list: () => undefined }))} />
</section>

<style>
  .arena {
    position: relative;
    display: grid;
    grid-template-columns: 1fr 1fr;
    column-gap: 20%;
    align-items: center;
    min-height: 320px;
  }
  .side {
    position: relative;
    justify-self: end;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: var(--s-4);
    width: min(100%, 300px);
    aspect-ratio: 1;
    padding: var(--s-6);
    border: 2px solid var(--c);
    border-radius: var(--r-full);
    background: radial-gradient(circle, color-mix(in oklab, var(--c) 8%, transparent), color-mix(in oklab, var(--c) 26%, transparent));
    transition:
      transform var(--slow) var(--ease),
      background-color var(--fast) var(--ease);
  }
  .right {
    justify-self: start;
  }
  .side:hover:not(:disabled),
  .side.on {
    background-color: color-mix(in oklab, var(--c) 24%, transparent);
    transform: scale(1.03);
  }
  .side:disabled {
    opacity: 1;
  }
  .word {
    font-size: var(--t-5);
    font-weight: 700;
    text-align: center;
    text-wrap: balance;
  }
  .song {
    position: absolute;
    left: 50%;
    top: 50%;
    display: grid;
    place-items: center;
    width: 112px;
    height: 112px;
    margin: -56px;
    padding: 0;
    border-radius: var(--r-full);
    background: var(--surface-4);
    box-shadow: var(--shadow);
    transition:
      transform var(--slow) var(--ease),
      background-color var(--fast) var(--ease);
  }
  .song.playing {
    background: var(--accent);
    color: var(--accent-text);
  }
  .song.left {
    transform: translateX(-200px) scale(0.6);
  }
  .song.right {
    transform: translateX(200px) scale(0.6);
  }
</style>
