<script lang="ts">
  // Choose one song: from the library by typing, or an audio file from any folder.
  import { untrack } from 'svelte'
  import { ArrowUp, FileMusic, Folder } from '@lucide/svelte'
  import { api, errorText, type FolderList, type Track, type TrackPage } from '../lib/api'
  import * as f from '../lib/format'
  import { fromList, play, player, toggle } from '../lib/player.svelte'
  import { studio, type Song } from '../lib/reference.svelte'
  import Dialog from './Dialog.svelte'
  import Loading from './Loading.svelte'
  import PlayCover from './PlayCover.svelte'

  let { title, start, only, library = false, onpick, onclose }: { title: string; start: 'library' | 'file'; only?: 'file'; /** no files */ library?: boolean; onpick: (s: Song) => void; onclose: () => void } = $props()

  let from = $state(untrack(() => start))
  let query = $state('')
  let songs = $state<Track[] | null>(null)
  let listing = $state<FolderList | null>(null)
  let error = $state<string | null>(null)

  $effect(() => {
    if (from !== 'library') return
    const q = query.trim()
    let on = true
    const timer = setTimeout(() => {
      api.get<TrackPage>('/api/tracks', { q: q || null, limit: 30, sort: q ? null : 'added', desc: q ? null : true })
        .then((p) => on && ((songs = p.items), (error = null)))
        .catch((e) => on && (error = errorText(e)))
    }, q ? 150 : 0)
    return () => ((on = false), clearTimeout(timer))
  })

  async function load(path: string | null) {
    error = null
    try {
      listing = await api.get<FolderList>('/api/fs/folders', { path, audio: true })
      studio.folder = listing.path
    } catch (e) {
      error = errorText(e)
      if (!listing && path) await load(null) // the folder from last time is gone
    }
  }
  $effect(() => {
    if (from === 'file' && !untrack(() => listing)) void load(untrack(() => studio.folder))
  })
</script>

<Dialog {title} width="42rem" {onclose}>
  {#if !only && !library}<div class="seg" role="group" aria-label="Where the song is">
    <button aria-pressed={from === 'file'} onclick={() => (from = 'file')}>A file</button>
    <button aria-pressed={from === 'library'} onclick={() => (from = 'library')}>My library</button>
  </div>{/if}
  {#if from === 'library'}
    <!-- svelte-ignore a11y_autofocus -->
    <input type="search" placeholder="Title or artist" aria-label="Search the library" bind:value={query} data-autofocus autofocus />
    {#if error}<p class="tone-bad" role="alert">{error}</p>
    {:else if !songs}<Loading rows={5} />
    {:else if !songs.length}<p class="muted">Nothing found.</p>
    {:else}
      <ul aria-label="Songs">
        {#each songs as t (t.id)}
          <li class="song">
            <PlayCover name={t.title ?? t.filename} trackId={t.id} seed={t.artist ?? ''} size={32} on={player.playing && player.track?.id === t.id} onclick={() => (player.track?.id === t.id ? toggle() : play(t, { list: fromList([t]) }))} />
            <button class="ghost row" onclick={() => onpick({ source: { track_id: t.id }, title: t.title ?? t.filename, artist: t.artist ?? '' })}>
              <span class="what"><b>{t.title ?? t.filename}</b><span class="muted">{t.artist ?? ''}</span></span>
              <span class="num muted">{t.duration_s ? f.duration(t.duration_s) : ''}</span>
            </button>
          </li>
        {/each}
      </ul>
    {/if}
  {:else}
    <div class="where">
      <button class="small" disabled={!listing?.path} onclick={() => load(listing?.parent ?? null)}><ArrowUp size={15} /> Up</button>
      <span class="clip muted" title={listing?.path}>{listing?.path ?? 'Where is the file?'}</span>
    </div>
    {#if error}<p class="tone-bad" role="alert">{error}</p>{/if}
    {#if !listing}<Loading rows={5} />
    {:else}
      <ul aria-label="Folders and files">
        {#each listing.folders as d (d.path)}
          <li><button class="ghost row" onclick={() => load(d.path)}><Folder size={18} /><span class="what">{d.name}</span></button></li>
        {/each}
        {#each listing.files as d (d.path)}
          <li><button class="ghost row" onclick={() => onpick({ source: { path: d.path }, title: d.name, artist: '' })}><FileMusic size={18} /><span class="what"><b>{d.name}</b></span></button></li>
        {/each}
        {#if listing.path && !listing.files.length}<li class="muted none">No audio files in this folder.</li>{/if}
      </ul>
    {/if}
  {/if}
  {#snippet buttons()}<button onclick={onclose}>Cancel</button>{/snippet}
</Dialog>

<style>
  input {
    width: 100%;
    margin-top: var(--s-5);
  }
  .where {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-top: var(--s-5);
  }
  ul {
    height: 22rem;
    margin: var(--s-5) 0 0;
    padding: 0;
    overflow: auto;
    list-style: none;
  }
  .song {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    padding-left: var(--s-2);
  }
  .row {
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: var(--s-5);
    width: 100%;
    height: auto;
    min-height: var(--control);
    padding: var(--s-3) var(--s-4);
    color: var(--text);
    text-align: left;
  }
  .what {
    display: grid;
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .none {
    padding: var(--s-4);
  }
</style>
