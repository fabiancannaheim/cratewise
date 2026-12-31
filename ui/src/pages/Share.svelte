<script lang="ts">
  // Share my library: on the left what goes along, on the right exactly what the file will hold.
  // The file is made from the preview shown, so the two can't differ.
  import { ArrowLeft, CircleCheck, Download, FolderSync, SearchX, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, saveFrom, type Playlist } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { count, date, plural } from '../lib/format'
  import type { ShareState } from '../lib/friends.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import FactRows from '../components/FactRows.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import Loading from '../components/Loading.svelte'

  type Preview = { preview: string; songs: number; left_out: number; playlists: { name: string; songs: number }[] }

  let name = $state('')
  let genres = $state(true)
  let ticked = $state<number[]>([])
  let lists = $state<Playlist[]>([])
  let preview = $state<Preview | null>(null)
  let error = $state<string | null>(null)
  let working = $state(false)
  let saving = $state(false)
  let saved = $state(false)
  let shown = $state<'songs' | 'left'>('songs')
  let typed = $state('')
  let nameError = $state<string | null>(null)
  let nameBox: HTMLInputElement | undefined = $state()
  let shared = $state<ShareState | null>(null)
  let how = $state<'file' | 'folder'>('file')
  let folder = $state('')
  let folderError = $state<string | null>(null)

  onMount(() => {
    api.get<ShareState>('/api/share').then((s) => {
      shared = s
      name ||= s.name
      if (s.folder) {
        how = 'folder'
        folder = s.folder
        genres = s.genres
        ticked = s.playlists
      }
    }).catch(() => {}).finally(() => void make())
    api.get<Playlist[]>('/api/playlists').then((all) => (lists = all)).catch(() => {})
  })

  // One at a time: the server keeps only the newest preview.
  let again = false
  async function make() {
    saved = false
    if (working) {
      again = true
      return
    }
    working = true
    do {
      again = false
      try {
        const got = await api.post<Preview>('/api/share/preview', { genres, playlists: ticked })
        if (!again) preview = got
        error = null
      } catch (e) {
        error = errorText(e)
      }
    } while (again)
    working = false
  }
  function tick(id: number, on: boolean) {
    ticked = on ? [...ticked, id] : ticked.filter((x) => x !== id)
    void make()
  }

  function named(): boolean {
    if (name.trim()) return true
    nameError = 'Your friends need a name to know you by.'
    nameBox?.focus()
    return false
  }
  async function start() {
    if (!named()) return
    saving = true
    folderError = null
    try {
      shared = await api.post<ShareState>('/api/share/folder', { preview: preview!.preview, name, folder })
      saved = true
    } catch (e) {
      folderError = errorText(e)
    }
    saving = false
  }
  async function stop() {
    const yes = await ask({
      title: 'Stop sharing in this folder?',
      text: 'Your file is removed from the folder. Friends who already have your list, and the trash of the cloud service, may still have a copy.',
      action: 'Stop sharing',
      danger: true,
    })
    if (yes === null) return
    try {
      const got = await api.del<ShareState & { was: 'removed' | 'later' | 'kept' }>('/api/share/folder')
      shared = got
      saved = false
      if (got.was === 'removed') toast('Your file is removed from the folder')
      else if (got.was === 'later') toast("The folder can't be reached. Your file is removed as soon as it's back.", { tone: 'info' })
      else toast('Sharing stopped. The file in the folder is no longer yours, so it was left alone.', { tone: 'info' })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function save() {
    if (!named()) return
    saving = true
    try {
      await saveFrom('/api/share/file', { preview: preview!.preview, name })
      saved = true
    } catch (e) {
      error = errorText(e)
    }
    saving = false
  }
  const params = $derived({ ...(typed.trim() && { q: typed.trim() }), ...(shown === 'left' && { left_out: true }) })
</script>

<div class="share">
  <section class="choose" aria-label="What to share">
    <a class="button ghost back" href="#/friends"><ArrowLeft size={16} /> Friends</a>
    <h1>Share my library</h1>
    <p class="muted">Makes a small file for your friends. It holds facts about your songs, never the music.</p>

    <label class="field">
      <span>Your name</span>
      <input bind:this={nameBox} bind:value={name} maxlength="80" placeholder="How friends know you" aria-invalid={!!nameError} aria-describedby={nameError ? 'name-error' : undefined} oninput={() => ((nameError = null), (saved = false))} />
      {#if nameError}<span class="bad" id="name-error">{nameError}</span>{/if}
    </label>

    <label class="check"><input type="checkbox" bind:checked={genres} onchange={make} /> <span>My genres</span></label>

    {#if lists.length}
      <fieldset>
        <legend>Playlists <span class="muted">none unless you tick them</span></legend>
        <div class="lists">
          {#each lists as p (p.id)}
            <label class="check"><input type="checkbox" checked={ticked.includes(p.id)} onchange={(e) => tick(p.id, e.currentTarget.checked)} /> <span class="clip" title={p.name}>{p.name}</span></label>
          {/each}
        </div>
      </fieldset>
    {/if}

    <div class="how">
      <div class="seg" role="group" aria-label="How to share">
        <button aria-pressed={how === 'file'} onclick={() => ((how = 'file'), (saved = false))}>As a file</button>
        <button aria-pressed={how === 'folder'} onclick={() => ((how = 'folder'), (saved = false))}>In a shared folder</button>
      </div>
      {#if how === 'folder'}
        {#if shared?.folder}
          <p class="at"><FolderSync size={18} /><span><b class="path">{shared.folder}</b><span class="muted small">{#if shared.written_at}Your file there is from {date(shared.written_at)}. It stays up to date while Cratewise is open.{/if}</span></span></p>
          {#if shared.error}<p class="at"><TriangleAlert size={18} class="warn" /><span>{shared.error}</span></p>{/if}
        {:else}
          <p class="muted small">Choose a folder that kDrive, Dropbox or a similar program syncs with your friends. Cratewise keeps your file there up to date and finds theirs. Everybody with access to the folder can read and replace what's in it.</p>
          <FolderPicker bind:value={folder} />
        {/if}
        {#if folderError}<p class="bad" role="alert">{folderError}</p>{/if}
      {/if}
    </div>

    {#if how === 'file'}
      <button class="primary big" disabled={!preview?.songs || working || saving} onclick={save}><Download size={18} /> {saving ? 'Saving…' : working && preview ? 'Updating the preview…' : 'Save the file'}</button>
    {:else}
      <button class="primary big" disabled={!preview?.songs || working || saving || !folder.trim()} onclick={start}><FolderSync size={18} /> {saving ? 'Saving…' : working && preview ? 'Updating the preview…' : shared?.folder ? 'Update what I share' : 'Start sharing here'}</button>
      {#if shared?.folder}<button onclick={stop}>Stop sharing…</button>{/if}
    {/if}
    <div role="status">
      {#if saved && how === 'folder'}
        <p class="done"><CircleCheck size={18} /> <span>Your library is in the folder. Friends who use the same folder find it on their Friends page.</span></p>
      {:else if saved}
        <p class="done"><CircleCheck size={18} /> <span>Saved in your Downloads folder. Send it to your friends; they open it on their Friends page.</span></p>
      {/if}
    </div>
    <p class="muted small">Never in the file: file names and folders, comments, when you got a song, ratings and moods, settings.</p>
  </section>

  <section class="see" aria-label="Preview">
    {#if error}
      <Loading {error} onretry={make} />
    {:else if !preview}
      <div class="gather"><Loading rows={8} /></div>
    {:else}
      <div class="top">
        <div class="seg" role="group" aria-label="Show">
          <button aria-pressed={shown === 'songs'} onclick={() => (shown = 'songs')}>In the file <span class="num">{count(preview.songs)}</span></button>
          <button aria-pressed={shown === 'left'} onclick={() => (shown = 'left')}>Left out <span class="num">{count(preview.left_out)}</span></button>
        </div>
        <input type="search" placeholder="Search the preview" aria-label="Search the preview" bind:value={typed} />
      </div>
      <p class="muted say">
        {#if shown === 'songs'}
          Every column is everything your friends will see{#if preview.playlists.length}, plus {plural(preview.playlists.length, 'playlist')}: {preview.playlists.map((p) => p.name).join(', ')}{/if}. Copies of a song count once.
        {:else}
          These songs are known only by their file name, so they stay private. Give them a title and artist to share them.
        {/if}
      </p>
      <FactRows url="/api/share/preview/{preview.preview}" {params} label={shown === 'songs' ? 'Songs in the file' : 'Songs left out'} isrc ongone={make}>
        {#snippet empty()}
          {#if typed.trim()}
            <EmptyState icon={SearchX} title="No songs match" text="Nothing in this list has these words."><button onclick={() => (typed = '')}>Show all</button></EmptyState>
          {:else if shown === 'left'}
            <EmptyState icon={CircleCheck} title="Nothing is left out" text="Every song has a title and an artist of its own." />
          {:else}
            <EmptyState icon={SearchX} title="Nothing to share yet" text="Once your songs have a title and an artist, they show up here."><a class="button" href="#/library">Go to the library</a></EmptyState>
          {/if}
        {/snippet}
      </FactRows>
    {/if}
  </section>
</div>

<style>
  .share {
    height: 100%;
    display: grid;
    grid-template-columns: minmax(18rem, 24rem) minmax(0, 1fr);
  }
  .choose {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    padding: var(--s-6) var(--s-7) var(--s-7);
    background: var(--surface);
    overflow: auto;
  }
  .choose > * {
    flex-shrink: 0;
    margin: 0;
  }
  .choose .back {
    align-self: flex-start;
    margin-left: calc(-1 * var(--s-5));
  }
  .field {
    display: grid;
    gap: var(--s-3);
  }
  .field input {
    font-size: var(--t-3);
  }
  .bad {
    color: var(--bad);
    font-size: var(--t-2);
  }
  .check {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
    cursor: pointer;
  }
  .check input {
    flex: none;
  }
  fieldset {
    min-width: 0;
    padding: 0;
    border: none;
  }
  legend {
    padding: 0;
  }
  legend .muted {
    margin-left: var(--s-3);
    font-size: var(--t-2);
  }
  .lists {
    max-height: 16rem;
    margin-top: var(--s-3);
    overflow: auto;
  }
  .clip {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .done {
    display: flex;
    gap: var(--s-4);
    margin: 0;
  }
  .done :global(svg) {
    flex: none;
    margin-top: var(--s-1);
    color: var(--ok);
  }
  .how {
    display: grid;
    gap: var(--s-5);
  }
  .how p {
    margin: 0;
  }
  .how .seg {
    justify-self: start;
  }
  .at {
    display: flex;
    gap: var(--s-4);
  }
  .at :global(svg) {
    flex: none;
    color: var(--muted);
  }
  .at :global(.warn) {
    color: var(--warn);
  }
  .path,
  .at .small {
    display: block;
    overflow-wrap: anywhere;
  }
  .path {
    font-weight: 600;
  }
  .small {
    font-size: var(--t-2);
  }
  .see {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    padding-top: var(--s-6);
  }
  .top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4);
    padding: 0 var(--s-6);
  }
  .say {
    margin: var(--s-4) 0 var(--s-5);
    padding: 0 var(--s-6);
    font-size: var(--t-2);
  }
  .gather {
    padding: 0 var(--s-6);
  }
</style>
