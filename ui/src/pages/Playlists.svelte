<script lang="ts">
  // Playlists (version 2, docs/PLAN_V2.md): connect Spotify, import playlists / Liked
  // Songs / CSV files, and look at an imported playlist. Matching with the library: M9.
  import { onMount } from 'svelte'
  import {
    api,
    errorText,
    type Job,
    type Playlist,
    type PlaylistItem,
    type SpotifyPlaylist,
    type SpotifyStatus,
  } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import SpotifyConnect from '../components/SpotifyConnect.svelte'

  let imported = $state<Playlist[]>([])
  let status = $state<SpotifyStatus | null>(null)
  let remote = $state<SpotifyPlaylist[] | null>(null)
  let remoteError = $state<string | null>(null)
  let loadingRemote = $state(false)
  let picked = $state(new Set<string>())
  let message = $state<{ text: string; error: boolean } | null>(null)
  let detail = $state<(Playlist & { items: PlaylistItem[] }) | null>(null)
  let csvName = $state('')
  let csvInput: HTMLInputElement | undefined = $state()
  let filter = $state('')

  const openId = $derived(Number(route.params.get('id')) || null)

  function say(text: string, error = false) {
    message = { text, error }
  }

  async function loadImported() {
    try {
      imported = await api.get<Playlist[]>('/api/playlists')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function loadRemote() {
    loadingRemote = true
    remoteError = null
    try {
      remote = (await api.get<{ items: SpotifyPlaylist[] }>('/api/spotify/playlists')).items
    } catch (e) {
      remoteError = errorText(e)
    } finally {
      loadingRemote = false
    }
  }

  function onStatus(s: SpotifyStatus) {
    status = s
    if (s.connected && remote === null) loadRemote()
    if (!s.connected) remote = null
  }

  $effect(() => {
    const id = openId
    detail = null
    if (id) {
      api
        .get<Playlist & { items: PlaylistItem[] }>(`/api/playlists/${id}`)
        .then((d) => (detail = d))
        .catch((e) => say(errorText(e), true))
    }
  })

  onMount(() => {
    // Back from Spotify's login page: show what happened, then tidy the address.
    const p = new URLSearchParams(route.params)
    const connected = p.get('connected')
    const failed = p.get('spotify_error')
    if (connected) say(`Connected to Spotify as ${connected}. Pick the playlists to import.`)
    if (failed) say(failed, true)
    if (connected || failed) {
      p.delete('connected')
      p.delete('spotify_error')
      replaceParams(p)
    }
    loadImported()
    return whenJobFinishes((job: Job) => {
      if (job.kind !== 'spotify_import') return
      loadImported()
      if (status?.connected) loadRemote()
      if (job.status === 'completed') {
        const r = job.result as { imported?: { name: string; tracks: number }[]; failed?: number } | null
        const n = r?.imported?.length ?? 0
        say(
          `Imported ${n} playlist${n === 1 ? '' : 's'}.` +
            (r?.failed ? ` ${r.failed} couldn't be imported: see Jobs for the reason.` : ''),
          !!r?.failed,
        )
      } else say(job.message ?? `Import ${job.status}.`, true)
    })
  })

  function toggle(id: string) {
    const next = new Set(picked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    picked = next
  }

  async function importPicked() {
    const ids = [...picked]
    const liked = ids.includes('liked')
    try {
      await api.post('/api/jobs', {
        kind: 'spotify_import',
        params: { playlists: ids.filter((i) => i !== 'liked'), liked },
      })
      picked = new Set()
      say('Importing: see the status bar.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function importCsv() {
    const file = csvInput?.files?.[0]
    if (!file) return
    try {
      const text = await file.text()
      const name = csvName.trim() || file.name.replace(/\.csv$/i, '')
      const p = await api.post<Playlist>('/api/playlists/import-csv', { name, text })
      say(`Imported "${p.name}" with ${p.track_count} tracks.`)
      csvName = ''
      if (csvInput) csvInput.value = ''
      await loadImported()
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function forget(p: Playlist) {
    if (!confirm(`Forget "${p.name}" in Cratewise? Nothing changes on Spotify or in your music folder.`)) return
    try {
      await api.del(`/api/playlists/${p.id}`)
      if (openId === p.id) close()
      await loadImported()
      if (status?.connected) loadRemote()
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function open(id: number) {
    const p = new URLSearchParams(route.params)
    p.set('id', String(id))
    replaceParams(p)
  }

  function close() {
    const p = new URLSearchParams(route.params)
    p.delete('id')
    replaceParams(p)
  }

  const sourceLabel: Record<string, string> = { spotify: 'Spotify', spotify_liked: 'Spotify', csv: 'CSV file' }
  const shown = $derived(
    (remote ?? []).filter((p) => !filter.trim() || p.name.toLowerCase().includes(filter.trim().toLowerCase())),
  )
</script>

<div class="page playlists">
  {#if detail}
    <div class="head">
      <button class="link" onclick={close}>← All playlists</button>
    </div>
    <h1>{detail.name}</h1>
    <p class="muted">
      {sourceLabel[detail.source]}{detail.owner ? ` · by ${detail.owner}` : ''} · {f.count(detail.track_count)} tracks ·
      imported {f.date(detail.imported_at)}
      {#if detail.url}· <a href={detail.url} target="_blank" rel="noreferrer">open in Spotify</a>{/if}
    </p>
    <p class="muted small">Next step (coming soon): which of these you already own, and a shopping list for the rest.</p>
    <table class="plain">
      <thead><tr><th>#</th><th>Artist</th><th>Title</th><th>Mix</th><th>Time</th><th>ISRC</th><th></th></tr></thead>
      <tbody>
        {#each detail.items as it (it.position)}
          <tr>
            <td class="muted">{it.position + 1}</td>
            <td>{it.artist}</td>
            <td>{it.title}</td>
            <td>{it.mix ?? ''}</td>
            <td class="num">{f.duration(it.duration_s)}</td>
            <td class="mono small muted">{it.isrc ?? ''}</td>
            <td>{#if it.url}<a class="small" href={it.url} target="_blank" rel="noreferrer">Spotify</a>{/if}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  {:else}
    <h1>Playlists</h1>
    <p class="muted">
      Import playlists to see which tracks you already have and which are missing. Cratewise only reads them.
    </p>
    {#if message}<p class={{ error: message.error, 'tone-ok': !message.error }}>{message.text}</p>{/if}

    {#if imported.length}
      <section>
        <h2>Imported</h2>
        <div class="cards">
          {#each imported as p (p.id)}
            <div class="card pl">
              <button class="link name" onclick={() => open(p.id)}>{p.name}</button>
              <div class="muted small">
                {sourceLabel[p.source]} · {f.count(p.track_count)} tracks · {f.date(p.imported_at)}
              </div>
              <button class="link small forget" onclick={() => forget(p)}>Forget</button>
            </div>
          {/each}
        </div>
      </section>
    {/if}

    <section class="card">
      <h2>Spotify</h2>
      <SpotifyConnect onchange={onStatus} />
      {#if status?.connected}
        <div class="toolbar">
          <input placeholder="Find a playlist…" bind:value={filter} />
          <button class="small" disabled={loadingRemote} onclick={loadRemote}>{loadingRemote ? 'Loading…' : 'Reload'}</button>
          <span class="spacer"></span>
          <button class="primary" disabled={!picked.size} onclick={importPicked}>
            Import {picked.size ? picked.size : ''} selected
          </button>
        </div>
        {#if remoteError}<p class="error">{remoteError}</p>{/if}
        {#if remote}
          <table class="plain">
            <thead><tr><th></th><th>Playlist</th><th>By</th><th class="num">Tracks</th><th>In Cratewise</th></tr></thead>
            <tbody>
              {#each shown as p (p.id)}
                <tr class={{ sel: picked.has(p.id) }}>
                  <td><input type="checkbox" checked={picked.has(p.id)} onchange={() => toggle(p.id)} aria-label="Select {p.name}" /></td>
                  <td>
                    {p.name}
                    {#if p.url}<a class="small muted" href={p.url} target="_blank" rel="noreferrer">↗</a>{/if}
                  </td>
                  <td class="muted">{p.owner ?? ''}</td>
                  <td class="num">{f.count(p.tracks)}</td>
                  <td>
                    {#if p.imported_id}
                      <button class="link small" onclick={() => open(p.imported_id!)}>imported</button>
                      {#if p.changed}<span class="badge tone-warn" title="Changed on Spotify since the import: import again"
                          >changed</span
                        >{/if}
                    {:else}<span class="muted small">–</span>{/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        {/if}
      {/if}
    </section>

    <section class="card">
      <h2>From a CSV file</h2>
      <p class="muted small">
        For playlists Spotify doesn't let personal apps read (Discover Weekly and other Spotify-made playlists), or
        lists from elsewhere: a CSV file with artist and title columns, e.g. made with
        <a href="https://exportify.app" target="_blank" rel="noreferrer">Exportify</a>.
      </p>
      <div class="toolbar">
        <input type="file" accept=".csv,text/csv" bind:this={csvInput} />
        <input placeholder="Name (default: file name)" bind:value={csvName} />
        <button onclick={importCsv}>Import CSV</button>
      </div>
    </section>
  {/if}
</div>

<style>
  .playlists {
    max-width: 1100px;
  }
  section {
    margin-bottom: 1.2rem;
  }
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
    gap: 0.6rem;
  }
  .pl {
    position: relative;
    padding: 0.7rem 0.9rem;
  }
  .pl .name {
    font-weight: 600;
    text-align: left;
  }
  .forget {
    position: absolute;
    top: 0.5rem;
    right: 0.6rem;
    opacity: 0.6;
  }
  .toolbar {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    margin: 0.6rem 0;
    flex-wrap: wrap;
  }
  .spacer {
    flex: 1;
  }
  .num {
    text-align: right;
  }
  .small {
    font-size: 0.85rem;
  }
  tr.sel td {
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
</style>
