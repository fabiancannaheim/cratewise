<script lang="ts">
  // One stop of "Wander" (D-141): a song Cratewise has doubts about, and the genre it is in.
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { duration } from '../../lib/format'
  import { titleOf, type Round, type Song } from '../../lib/games'
  import PlayCover from '../PlayCover.svelte'
  import Waveform from '../Waveform.svelte'

  let { round, hear }: { round: Round; hear: (s: Song) => void } = $props()
  const song = $derived(round.songs[0])
  const on = $derived(player.track?.id === song.id)
</script>

<div class="stop">
  <div class="cover"><PlayCover trackId={song.id} seed={song.artist} size="fill" always name={titleOf(song)} on={on && player.playing} onclick={() => hear(song)} /></div>
  <p><b>{titleOf(song)}</b><span class="muted">{song.artist ?? 'Unknown artist'}</span></p>
</div>
<section aria-label="Playing">
  <Waveform trackId={song.id} duration={song.duration_s ?? 0} position={on ? player.time : null} getPosition={currentTime} animate={on && player.playing} height={56}
    onseek={(t) => (on ? seek(t) : play(song, { startAt: t, list: () => undefined }))} />
  <span class="num muted">{duration(on ? player.time : 0)} of {duration(song.duration_s ?? 0)}</span>
</section>

<style>
  .stop {
    display: grid;
    justify-items: center;
    gap: var(--s-5);
  }
  .cover {
    width: min(300px, 38vh);
  }
  section {
    width: min(100%, 800px);
    margin: 0 auto;
    text-align: center;
  }
  p {
    display: grid;
    margin: 0;
    text-align: center;
  }
</style>
