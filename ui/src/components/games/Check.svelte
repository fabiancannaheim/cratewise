<script lang="ts">
  // One song between two sides; it goes where you say. "Can you tell them apart?" (D-131): a song without its name between
  // two genres. "Two things in here?" (D-139): between the two songs you chose.
  import Artwork from '../Artwork.svelte'
  import PlayCover from '../PlayCover.svelte'
  import PlayIcon from '../PlayIcon.svelte'
  import { familySlots, genreState, seriesColor, slotOf } from '../../lib/genres.svelte'
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { titleOf, type Round, type Song } from '../../lib/games'
  import Waveform from '../Waveform.svelte'

  let { round, gone, busy, hear, onchoose }: {
    round: Round
    /** Where the song is flying to: a genre of the pair, a side (0, 1), or null. */
    gone: number | null
    busy: boolean
    hear: (s: Song) => void
    onchoose: (genre: number) => void
  } = $props()

  const song = $derived(round.songs[0])
  const on = $derived(player.track?.id === song.id)
  const slots = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const sides = $derived<{ id: number; name: string; song?: Song }[]>(round.pair ?? (round.ends ?? []).map((s, i) => ({ id: i, name: titleOf(s), song: s })))
  const colour = (id: number) => round.ends ? `var(--series-${id ? 2 : 1})` : (genreState.byId.has(id) ? seriesColor(slotOf(id, slots, genreState.byId)) : 'var(--series-other)')
</script>

<div class="arena">
  {#each sides as g, i (g.id)}
   <div class={['cell', i ? 'right' : 'left']}>
    <button class={['side',{ like: g.song }, i ? 'right' : 'left', { on: gone === g.id }]} style:--c={colour(g.id)} disabled={busy} onclick={() => onchoose(g.id)}>
      {#if g.song}<span class="small">Like</span>{/if}<span class="word">{g.name}</span><kbd>{i ? '→' : '←'}</kbd>
    </button>
    {#if g.song}<div class="end"><PlayCover trackId={g.song.id} seed={g.song.artist} size={88} always name={g.name} on={player.track?.id === g.song.id && player.playing} onclick={() => hear(g.song!)} /></div>{/if}
   </div>
  {/each}
  <button class={['song', { playing: on && player.playing, left: gone !== null && gone === sides[0]?.id, right: gone !== null && gone === sides[1]?.id }]} aria-label="{song.title}: {on && player.playing ? 'pause' : 'play'}" onclick={() => hear(song)}>{#if round.ends}<Artwork trackId={song.has_artwork ? song.id : null} seed={song.artist} size="fill" radius="var(--r-full)" />{/if}<span class={{ disc: round.ends }}><PlayIcon playing={on && player.playing} size={round.ends ? 20 : 32} /></span></button>
</div>
{#if round.ends}<p class="what"><b>{titleOf(song)}</b><span class="muted">{song.artist ?? 'Unknown artist'}</span></p>{/if}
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
  .cell {
    position: relative;
    justify-self: end;
    width: min(100%, 300px);
  }
  .end {
    position: absolute;
    top: var(--s-6);
    left: 50%;
    transform: translateX(-50%);
  }
  .side.like {
    padding-top: calc(2 * var(--s-9) + var(--s-7)); /* the cover above */
    align-content: start;
    gap: var(--s-2);
  }
  .like .word {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: var(--t-4);
  }
  .side {
    position: relative;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: var(--s-4);
    width: 100%;
    aspect-ratio: 1;
    padding: var(--s-6);
    border: 2px solid var(--c);
    border-radius: var(--r-full);
    background: radial-gradient(circle, color-mix(in oklab, var(--c) 8%, transparent), color-mix(in oklab, var(--c) 26%, transparent));
    transition:
      transform var(--slow) var(--ease),
      background-color var(--fast) var(--ease);
  }
  .cell.right {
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
  .song > span {
    display: grid;
    place-items: center;
  }
  .song > .disc {
    position: absolute;
    inset: 0;
    width: 44px;
    height: 44px;
    margin: auto;
    border-radius: var(--r-full);
    background: var(--picture);
    color: var(--picture-text);
  }
  .what {
    display: grid;
    margin: 0;
    text-align: center;
  }
  .what b {
    font-size: var(--t-5);
    text-wrap: balance;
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
