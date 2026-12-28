<script lang="ts">
  // Beside a playlist: the song that was clicked. The same panel as in the Library, so its cues,
  // details and playlists are one click away without leaving the list.
  import { LibraryBig, ListPlus, MapPin, Pencil } from '@lucide/svelte'
  import type { Playing } from '../lib/player.svelte'
  import { fromList, play, player } from '../lib/player.svelte'
  import type { Track } from '../lib/api'
  import { openCues } from '../lib/cues.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { overlayOpen, ui } from '../lib/ui.svelte'
  import { EDITED } from '../lib/values'
  import AddToPlaylist from './AddToPlaylist.svelte'
  import EditDialog from './EditDialog.svelte'
  import TrackDetail from './TrackDetail.svelte'

  let { id, songs, onopen, onclose }: {
    id: number
    /** Your files of the playlist, in its order. */
    songs: Playing[]
    onopen: (id: number) => void
    onclose: () => void
  } = $props()

  let reload = $state(0)
  let adding = $state(false)
  let editing = $state(false)
  const at = $derived(songs.findIndex((s) => s.id === id))
  const neighbours = $derived(at < 0 ? undefined : fromList(songs))

  $effect(() => {
    const edited = () => reload++
    window.addEventListener(EDITED, edited)
    const stop = whenJobFinishes(edited)
    return () => {
      window.removeEventListener(EDITED, edited)
      stop()
    }
  })
  // This panel is the player for its song, so the bar below isn't shown as well.
  $effect(() => {
    ui.deck = id
    return () => (ui.deck = null)
  })
  // When the song shown here ends, the next one is shown.
  let playing: number | undefined
  $effect(() => {
    const now = player.track?.id
    if (now !== undefined && now !== playing && playing === id) onopen(now)
    playing = now
  })

  function step(by: 1 | -1) {
    const next = songs[at + by]
    if (!next) return
    if (player.playing && player.track?.id === id) play(next, { list: neighbours })
    onopen(next.id)
  }
  function cues() {
    openCues(id, at < 0 ? [] : [...new Set(songs.map((s) => s.id))])
  }
  function mixes(t: Track) {
    if (!t.bpm || !t.key_camelot) return
    navigate('library', { compatible_with: t.key_camelot, bpm_min: (t.bpm * 0.97).toFixed(1), bpm_max: (t.bpm * 1.03).toFixed(1), track: String(t.id) })
  }
  function keydown(e: KeyboardEvent) {
    if (e.defaultPrevented || overlayOpen() || adding || editing || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement).closest('input, select, textarea')) return
    const run = { escape: onclose, i: onclose, c: cues, e: () => (editing = true), p: () => (adding = true) }[e.key.toLowerCase()]
    if (!run) return
    e.preventDefault()
    run()
  }
</script>

<svelte:window onkeydown={keydown} />

<div class="side">
  <TrackDetail trackId={id} {reload} {neighbours} {onclose} {onopen} onstep={at < 0 ? undefined : step} onmixes={mixes}>
    {#snippet actions()}
      <button class="primary" onclick={cues} title="C"><MapPin size={16} /> Set cues</button>
      <button onclick={() => (editing = true)} title="E"><Pencil size={16} /> Edit</button>
      <button onclick={() => (adding = true)} title="P"><ListPlus size={16} /> Add to playlist</button>
      <a class="button" href={href('library', { track: id })}><LibraryBig size={16} /> Show in the library</a>
    {/snippet}
  </TrackDetail>
</div>
{#if editing}<EditDialog ids={[id]} onclose={() => (editing = false)} />{/if}
{#if adding}<AddToPlaylist ids={[id]} onclose={() => (adding = false)} />{/if}

<style>
  .side {
    min-width: 0;
    min-height: 0;
    container: song / size;
  }
</style>
