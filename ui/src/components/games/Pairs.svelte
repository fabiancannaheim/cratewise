<script lang="ts">
  // The start of "Two things in here?" (D-139): two songs of the genre that sound far apart. Is that the difference you mean?
  import { player, currentTime, play, seek } from '../../lib/player.svelte'
  import { titleOf, type Round, type Song } from '../../lib/games'
  import PlayCover from '../PlayCover.svelte'
  import Waveform from '../Waveform.svelte'

  let { round, which, hear }: { round: Round; which: number; hear: (s: Song) => void } = $props()
  const pair = $derived(round.pairs![which])
</script>

<div class="pair">
  {#each pair as s, i (s.id)}
    {@const on = player.track?.id === s.id}
    <section aria-label={titleOf(s)} style:--c="var(--series-{i + 1})">
      <PlayCover trackId={s.id} seed={s.artist} size={240} always name={titleOf(s)} on={on && player.playing} onclick={() => hear(s)} />
      <div class="who"><b title={titleOf(s)}>{titleOf(s)}</b><span class="muted">{s.artist ?? 'Unknown artist'}</span></div>
      <div class="wave"><Waveform trackId={s.id} duration={s.duration_s ?? 0} position={on ? player.time : null} getPosition={currentTime} animate={on && player.playing} height={48}
        onseek={(t) => (on ? seek(t) : play(s, { startAt: t, list: () => undefined }))} /></div>
    </section>
  {/each}
</div>

<style>
  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-8);
  }
  section {
    display: grid;
    justify-items: center;
    gap: var(--s-4);
    min-width: 0;
    padding-top: var(--s-5);
    border-top: 2px solid var(--c);
  }
  .who {
    display: grid;
    max-width: 100%;
    text-align: center;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .wave {
    width: 100%;
  }
</style>
