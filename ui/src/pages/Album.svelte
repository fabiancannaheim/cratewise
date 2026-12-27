<script lang="ts">
  // One album, like its sleeve: cover, Play, and every song of it in the library, in its order.
  // It is found from one of its songs (`of`), as two albums can have the same name.
  import { ArrowLeft, Disc3, ListPlus, Play } from '@lucide/svelte'
  import { api, ApiError, errorText, type Track } from '../lib/api'
  import { duration } from '../lib/format'
  import { fromList, play, player, toggle, type Playing } from '../lib/player.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import AddToPlaylist from '../components/AddToPlaylist.svelte'
  import Artwork from '../components/Artwork.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import SongRows from '../components/SongRows.svelte'
  import { onMount } from 'svelte'

  type Song = Track & { track_no: number | null; disc_no: number; copies: number }
  type Album = { album: string; artist: string; year: number | null; label: string | null; numbered: boolean; songs: Song[] }

  const of = $derived(Number(route.params.get('of')) || 0)
  let album = $state<Album | null>(null)
  let error = $state<string | null>(null)
  let none = $state(false)
  let adding = $state<number[] | null>(null)

  async function load(id: number) {
    error = null
    none = false
    try {
      const a = await api.get<Album>(`/api/tracks/${id}/album`)
      if (id === of) album = a
    } catch (e) {
      if (id !== of) return
      if (e instanceof ApiError && e.status === 404) none = true
      else error = errorText(e)
    }
  }
  $effect(() => {
    album = null
    load(of)
  })
  onMount(() => whenJobFinishes(() => load(of)))

  const songs = $derived(album?.songs ?? [])
  const list = $derived(fromList(songs as unknown as Playing[]))
  const cover = $derived(songs.find((s) => s.has_artwork))
  const seconds = $derived(songs.reduce((n, s) => n + (s.duration_s ?? 0), 0))
  const discs = $derived(new Set(songs.map((s) => s.disc_no)).size > 1)
  const here = $derived(songs.some((s) => s.id === player.track?.id))
  const facts = $derived(
    album ? [album.year, album.label, `${songs.length} song${songs.length === 1 ? '' : 's'}`, duration(seconds)].filter(Boolean).join(' · ') : '',
  )
  const place = (t: Track) => {
    const s = t as Song
    return s.track_no ? (discs ? `${s.disc_no}-${s.track_no}` : String(s.track_no)) : ''
  }
  const copies = (t: Track) => ((t as Song).copies > 1 ? `${(t as Song).copies} copies` : '')
</script>

<div class="page">
  {#if error}
    <Loading {error} onretry={() => load(of)} />
  {:else if none}
    <EmptyState icon={Disc3} title="No album here" text="This song names no album, or it is no longer in your library.">
      <a class="button" href="#/library">Go to the library</a>
    </EmptyState>
  {:else if album}
    <button class="ghost back" onclick={() => history.back()}><ArrowLeft size={16} /> Back</button>
    <header>
      <div class="cover"><Artwork trackId={cover?.id} size={208} seed={album.artist} radius="var(--radius-lg)" /></div>
      <div class="text">
        <p class="muted">Album</p>
        <h1>{album.album}</h1>
        <p class="by">{album.artist}</p>
        <p class="muted num">{facts}</p>
        <div class="buttons">
          <button class="primary big" onclick={() => (here ? toggle() : play(songs[0] as unknown as Playing, { list }))}>
            {#if here}<PlayIcon playing={player.playing} size={18} /> {player.playing ? 'Pause' : 'Play'}{:else}<Play size={18} /> Play{/if}
          </button>
          <button class="big" onclick={() => (adding = songs.map((s) => s.id))}><ListPlus size={18} /> Add to playlist…</button>
        </div>
      </div>
    </header>
    <SongRows {songs} label="Songs of {album.album}" lead={album.numbered ? place : undefined} note={copies} />
    <p class="muted end">
      Only songs you own are listed.
      {#if !album.numbered && songs.length > 1}They are in alphabetical order, because your files name no track numbers or haven't been read for them yet. "Look for new music" on Activity reads them.{/if}
    </p>
  {:else}
    <Loading />
  {/if}
</div>

{#if adding}<AddToPlaylist ids={adding} onclose={() => (adding = null)} />{/if}

<style>
  .back {
    margin: 0 0 var(--s-5) calc(-1 * var(--s-5));
  }
  header {
    display: flex;
    align-items: flex-end;
    gap: var(--s-7);
    margin-bottom: var(--s-7);
  }
  .cover {
    flex: none;
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  p {
    margin: 0;
  }
  h1 {
    margin: var(--s-2) 0 var(--s-3);
    font-size: var(--t-6);
    line-height: 1.15;
    overflow-wrap: anywhere;
  }
  .by {
    margin-bottom: var(--s-2);
    font-size: var(--t-4);
  }
  .buttons {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-6);
  }
  .end {
    max-width: 70ch;
    margin-top: var(--s-6);
    font-size: var(--t-2);
  }
</style>
