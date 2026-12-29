<script lang="ts">
  // One song as a landscape (D-104): see how it is built, and hear any spot with a click.
  import { ArrowLeft, Mountain } from '@lucide/svelte'
  import { api, ApiError, errorText, type Track } from '../lib/api'
  import { loadBeats, type Beats } from '../lib/cues.svelte'
  import { bpm } from '../lib/format'
  import { currentTime, play, player, seek, resume, toggle } from '../lib/player.svelte'
  import { route } from '../lib/router.svelte'
  import { loadRelief, type Relief } from '../lib/space/relief'
  import Artwork from '../components/Artwork.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import SongLand from '../components/charts/SongLand.svelte'

  const id = $derived(Number(route.params.get('id')) || 0)
  let track = $state.raw<Track | null>(null)
  let relief = $state.raw<Relief | null>(null)
  let beats = $state.raw<Beats | null>(null)
  let error = $state<string | null>(null)
  let none = $state(false)
  let bars = $state(0) // 0: the whole song
  let again = $state(0)

  $effect(() => {
    const n = id
    void again
    let gone = false
    track = relief = beats = error = null
    none = false
    const fail = (e: unknown) => {
      if (gone) return
      if (e instanceof ApiError && e.status === 404) none = true
      else error = errorText(e)
    }
    api.get<Track>(`/api/tracks/${n}`).then((r) => !gone && (track = r), fail)
    loadRelief(n).then((r) => {
      if (gone) return
      relief = r
      // The parts and the beat come a little later; without them it is still a landscape.
      loadBeats(n).then((b) => !gone && (beats = b), () => {})
    }, fail)
    return () => (gone = true)
  })

  const here = $derived(player.track?.id === id)
  const bar = $derived(240 / (beats?.bpm || track?.bpm || 120))
  const span = $derived(bars && relief ? Math.min(relief.seconds, bars * bar) : (relief?.seconds ?? 1))
  function playFrom(s: number) {
    if (!track) return
    if (!here) return play(track, { startAt: s })
    seek(s)
    if (!player.playing) resume()
  }
  const start = () => (here ? toggle() : track && play(track))
</script>

<div class="sound">
  {#if none}
    <EmptyState icon={Mountain} title="This song isn't here" text="It is no longer in your library, or its file can't be found.">
      <a class="button" href="#/library">Go to the library</a>
    </EmptyState>
  {:else if error}
    <Loading {error} onretry={() => again++} />
  {:else}
    <header>
      <button class="ghost icon" aria-label="Back" title="Back" onclick={() => history.back()}><ArrowLeft size={18} /></button>
      {#if track}
        <Artwork trackId={track.id} size={56} seed={track.artist} radius="var(--radius)" />
        <div class="who">
          <h1 title={track.title ?? track.filename}>{track.title ?? track.filename}{#if track.mix}{' '}<span>{track.mix}</span>{/if}</h1>
          <p>{track.artist ?? 'Unknown artist'}{#if track.bpm}<span class="muted num">{' '}· {bpm(track.bpm)} BPM</span>{/if}</p>
        </div>
        <button class="primary big" onclick={start}><PlayIcon playing={here && player.playing} size={18} /> {here && player.playing ? 'Pause' : 'Play'}</button>
        <div class="seg" role="group" aria-label="How much of the song">
          {#each [[0, 'Whole song'], [32, '32 bars'], [8, '8 bars']] as [n, name] (n)}<button aria-pressed={bars === n} onclick={() => (bars = n as number)}>{name}</button>{/each}
        </div>
      {/if}
    </header>
    {#if relief && track}
      <SongLand {relief} {beats} title={track.title ?? track.filename} {span} playing={here && player.playing} position={() => (here ? currentTime() : null)} onplay={playFrom} />
      <p class="how">Bass is in front, highs are at the back, and the higher, the louder. Click to play from there, drag with the right mouse button to turn.{#if relief.capped}{' '}Only the first part of this long file is shown.{/if}</p>
    {:else}
      <div class="wait" role="status"><Mountain size={32} /><p>Listening to the song…</p></div>
    {/if}
  {/if}
</div>

<style>
  .sound {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    height: 100%;
    min-height: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-6) var(--s-7) 0;
  }
  .who {
    flex: 1;
    min-width: 0;
  }
  h1,
  .who p {
    margin: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  h1 {
    font-size: var(--t-5);
  }
  h1 span {
    color: var(--muted);
    font-weight: 400;
  }
  .wait {
    flex: 1;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: var(--s-4);
    color: var(--muted);
  }
  .wait p {
    margin: 0;
  }
  .how {
    margin: 0;
    padding: 0 var(--s-7) var(--s-5);
    font-size: var(--t-2);
    color: var(--muted);
  }
</style>
