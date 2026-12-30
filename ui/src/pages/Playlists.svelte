<script lang="ts">
  import Loading from '../components/Loading.svelte'
  import { ArrowLeft, Ellipsis, FileSpreadsheet, FolderOpen, Heart, Import, LayoutGrid, List, ListMusic, Play, Plus, Trash2, Usb, WandSparkles } from '@lucide/svelte'
  import { ask } from '../lib/ask.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import { toast } from '../lib/toast.svelte'
  // Playlists: your own (M22), then the imported ones (version 2, docs/PLAN_V2.md): connect Spotify, import playlists / Liked
  // Songs / CSV files, and look at an imported playlist. Matching with the library: M9.
  import { onMount } from 'svelte'
  import {
    api,
    errorText,
    type Job,
    type Playlist,
    type SpotifyPlaylist,
    type SpotifyStatus,
  } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { remember, remembered } from '../lib/folds.svelte'
  import { navigate, replaceParams, route } from '../lib/router.svelte'
  import { ownedShare } from '../lib/match'
  import { askNewPlaylist, playPlaylist, tracks } from '../lib/playlists'
  import Coverage from '../components/Coverage.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Menu, { below, type MenuItem } from '../components/Menu.svelte'
  import Mosaic from '../components/Mosaic.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import EnergyShape from '../components/charts/EnergyShape.svelte'
  import { exportToUsb } from '../lib/usb.svelte'
  import Section from '../components/Section.svelte'
  import Select from '../components/Select.svelte'
  import PlaylistView from '../components/PlaylistView.svelte'
  import RekordboxImport from '../components/RekordboxImport.svelte'
  import SpotifyConnect from '../components/SpotifyConnect.svelte'

  let all = $state<Playlist[] | null>(null)
  let listError = $state<string | null>(null)
  const imported = $derived((all ?? []).filter((p) => p.source !== 'own'))

  // Many playlists: find by name, order, and a compact list instead of tiles.
  const FEW = 12 // tiles before "Show all"
  let search = $state('')
  let whole = $state<Record<string, boolean>>({})
  const order = $derived(remembered('playlists.order', 'name'))
  const compact = $derived(remembered('playlists.compact', false))
  const ORDERS = [
    { value: 'name', label: 'By name' },
    { value: 'new', label: 'Newest first' },
    { value: 'size', label: 'Most songs first' },
    { value: 'missing', label: 'Most missing first' },
  ]
  const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare
  const compare: Record<string, (a: Playlist, b: Playlist) => number> = {
    name: () => 0,
    new: (a, b) => b.imported_at.localeCompare(a.imported_at) || b.id - a.id,
    size: (a, b) => b.track_count - a.track_count,
    missing: (a, b) => (b.counts?.missing ?? 0) - (a.counts?.missing ?? 0),
  }
  const has = (name: string, text: string) => name.toLowerCase().includes(text.trim().toLowerCase())
  const listed = $derived(
    (all ?? []).filter((p) => has(p.name, search)).toSorted((a, b) => compare[order]?.(a, b) || byName(a.name, b.name)),
  )
  let status = $state<SpotifyStatus | null>(null)
  let remote = $state<SpotifyPlaylist[] | null>(null)
  let remoteError = $state<string | null>(null)
  let loadingRemote = $state(false)
  let picked = $state(new Set<string>())
  let csvName = $state('')
  let csvFile = $state('')
  let csvInput: HTMLInputElement | undefined = $state()
  let filter = $state('')

  const openId = $derived(Number(route.params.get('id')) || null)
  const importing = $derived(route.params.has('import'))
  const rekordbox = $derived(route.params.get('import') === 'rekordbox')
  function showImport(on: boolean, from = '1') {
    const p = new URLSearchParams(route.params)
    if (on) p.set('import', from)
    else p.delete('import')
    replaceParams(p)
  }

  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  function more(at: { x: number; y: number }, p: Playlist) {
    const own = p.source === 'own'
    menu = {
      ...at,
      items: [
        { label: 'Open', icon: FolderOpen, onclick: () => open(p.id) },
        { label: 'Play', icon: Play, onclick: () => playPlaylist(p.id), disabled: !mine(p) },
        { label: 'Export to USB…', icon: Usb, onclick: () => exportToUsb([p.id]), disabled: !mine(p) },
        { label: 'Build a set from it…', icon: WandSparkles, onclick: () => navigate('set', { playlist: String(p.id) }), disabled: mine(p) < 3 },
        'separator',
        { label: own ? 'Delete this playlist' : 'Forget this playlist', icon: Trash2, onclick: () => forget(p), danger: true },
      ],
    }
  }
  const mine = (p: Playlist) => (p.counts ? p.counts.owned + p.counts.owned_edit : 0)
  /** "12 of 14 songs", and what is to do. */
  function facts(p: Playlist): string {
    if (p.source === 'own') return `${tracks(p.track_count)}${p.seconds ? `, ${f.duration(p.seconds)}` : ''}`
    const c = p.counts
    if (!c) return tracks(p.track_count)
    if (!c.missing && !c.uncertain) return `${tracks(p.track_count)}, complete`
    return `${f.count(mine(p))} of ${tracks(p.track_count)}${c.uncertain ? `, ${f.count(c.uncertain)} to check` : ''}`
  }

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function loadImported() {
    try {
      all = await api.get<Playlist[]>('/api/playlists')
      listError = null
    } catch (e) {
      if (all) say(errorText(e), true)
      listError = errorText(e)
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

  onMount(() => {
    // Back from Spotify's login page: show what happened, then tidy the address.
    const p = new URLSearchParams(route.params)
    const connected = p.get('connected')
    const failed = p.get('spotify_error')
    if (connected) say(`Connected to Spotify as ${connected}. Pick the playlists to import.`)
    if (failed) say(failed, true)
    if (connected || failed) {
      p.set('import', '1')
      p.delete('connected')
      p.delete('spotify_error')
      replaceParams(p)
    }
    loadImported()
    return whenJobFinishes((job: Job) => {
      if (job.kind !== 'spotify_import') return
      loadImported()
      if (status?.connected) loadRemote()
      if (job.status === 'completed') say(importSummary(job.result as ImportResult | null), !!(job.result as ImportResult)?.failed)
      else say(job.message ?? `Import ${job.status}.`, true)
    })
  })

  type ImportResult = {
    imported?: { name: string; tracks: number; added?: number; removed?: number }[]
    unchanged?: string[]
    failed?: number
  }

  /** "Playlist 0: 3 new, 1 removed · 2 already up to date". */
  function importSummary(r: ImportResult | null): string {
    const parts: string[] = []
    for (const p of r?.imported ?? []) {
      if (p.added === undefined) parts.push(`Imported ${p.name} (${tracks(p.tracks)})`)
      else if (!p.added && !p.removed) parts.push(`${p.name}: same songs, new order or details`)
      else parts.push(`${p.name}: ${p.added} new, ${p.removed} removed`)
    }
    const same = r?.unchanged?.length ?? 0
    if (same) parts.push(same === 1 && !parts.length ? `${r!.unchanged![0]} is up to date` : `${same} already up to date`)
    if (r?.failed) parts.push(`${r.failed} couldn't be imported: see Jobs for the reason`)
    return (parts.join(' · ') || 'Nothing to import') + '.'
  }

  async function refreshAll() {
    const spot = imported.filter((p) => p.source !== 'csv' && p.source_id)
    try {
      await api.post('/api/jobs', {
        kind: 'spotify_import',
        params: {
          playlists: spot.filter((p) => p.source === 'spotify').map((p) => p.source_id),
          liked: spot.some((p) => p.source === 'spotify_liked'),
          only_changed: true,
        },
      })
      say('Checking Spotify for changes…')
    } catch (e) {
      say(errorText(e), true)
    }
  }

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
      showImport(false)
      say('Importing: progress is shown on the left.')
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
      say(`Imported "${p.name}" with ${tracks(p.track_count)}.`)
      csvName = ''
      if (csvInput) csvInput.value = ''
      await loadImported()
      showImport(false)
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function forget(p: Playlist) {
    if (!(await ask(p.source === 'own' ? { title: `Delete “${p.name}”?`, text: 'Only the list is deleted. Your music files stay where they are.', action: 'Delete playlist', danger: true } : { title: `Forget “${p.name}”?`, text: 'Only Cratewise forgets it. Nothing changes on Spotify or in your music folder.', action: 'Forget playlist', danger: true }))) return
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
    p.delete('track')
    replaceParams(p)
  }

  function close() {
    const p = new URLSearchParams(route.params)
    p.delete('id')
    p.delete('track')
    replaceParams(p)
    loadImported() // decisions may have changed the counts
  }

  const shown = $derived((remote ?? []).filter((p) => has(p.name, filter)))
</script>

{#snippet cover(p: Playlist, size: number | 'fill')}
  {#if p.image_url}<img class="img" src={p.image_url} alt="" loading="lazy" />
  {:else if p.covers?.length}<Mosaic ids={p.covers} {size} radius={size === 'fill' ? 'var(--radius-lg)' : 'var(--radius-sm)'} />
  {:else}<span class="img none">{#if p.source === 'spotify_liked'}<Heart size={size === 'fill' ? 44 : 18} strokeWidth={1.5} />{:else}<ListMusic size={size === 'fill' ? 44 : 18} strokeWidth={1.5} />{/if}</span>{/if}
{/snippet}

{#snippet card(p: Playlist)}
  <li class="pl">
    <div class="cover">
      {@render cover(p, 'fill')}
      {#if mine(p)}<button class="listen" title="Play" aria-label="Listen to {p.name}" onclick={() => playPlaylist(p.id)}><PlayIcon size={20} /></button>{/if}
    </div>
    <div class="shape">{#if p.shape?.length}<EnergyShape values={p.shape} />{/if}</div>
    <div class="body">
      <button class="open" title={p.name} onclick={() => open(p.id)}>{p.name}</button>
      <button class="icon" aria-haspopup="menu" title="More" aria-label="More for {p.name}" onclick={(e) => more(below(e), p)}><Ellipsis size={17} /></button>
    </div>
    <div class="facts">{facts(p)}</div>
    {#if p.source !== 'own' && p.counts && mine(p) < p.track_count}<Coverage counts={p.counts} height={4} />{/if}
  </li>
{/snippet}

{#snippet line(p: Playlist)}
  <tr>
    <td><span class="who"><span class="mini">{#if mine(p)}<PlayCover name={p.name} size={32} onclick={() => playPlaylist(p.id)}>{@render cover(p, 32)}</PlayCover>{:else}{@render cover(p, 32)}{/if}</span><button class="link open-row" onclick={() => open(p.id)}>{p.name}</button></span></td>
    <td class="num">{f.count(p.track_count)}</td>
    <td>{#if p.shape?.length}<EnergyShape values={p.shape} height={20} />{/if}</td>
    <td class="when muted">{new Date(p.imported_at).toLocaleDateString()}</td>
    {#if p.source !== 'own'}
      <td>{#if p.counts}<Coverage counts={p.counts} height={6} />{/if}</td>
      <td class="num muted">{p.counts?.missing ? f.count(p.counts.missing) : ''}</td>
      <td class="num muted">{p.counts?.uncertain ? f.count(p.counts.uncertain) : ''}</td>
    {/if}
    <td class="end"><button class="icon" aria-haspopup="menu" title="More" aria-label="More for {p.name}" onclick={(e) => more(below(e), p)}><Ellipsis size={17} /></button></td>
  </tr>
{/snippet}

{#snippet group(id: string, items: Playlist[])}
  {#if compact}
    <table class="plain lines">
      <thead>
        <tr><th>Playlist</th><th class="num">Songs</th><th class="en">Energy</th><th class="when">{id === 'own' ? 'Made' : 'Imported'}</th>{#if id !== 'own'}<th class="cover">You own</th><th class="num">Missing</th><th class="num">To check</th>{/if}<th class="end"><span class="sr-only">More</span></th></tr>
      </thead>
      <tbody>{#each items as p (p.id)}{@render line(p)}{/each}</tbody>
    </table>
  {:else}
    {@const all = whole[id] || !!search.trim() || items.length <= FEW + 3}
    <ul class="cards">{#each all ? items : items.slice(0, FEW) as p (p.id)}{@render card(p)}{/each}</ul>
    {#if !all}<button class="more" onclick={() => (whole[id] = true)}>Show all {items.length}</button>
    {:else if whole[id] && !search.trim() && items.length > FEW + 3}<button class="more" onclick={() => (whole[id] = false)}>Show fewer</button>{/if}
  {/if}
{/snippet}

{#snippet imports()}
  <section>
    <h2>From Spotify</h2>
      <SpotifyConnect onchange={onStatus} onleft={loadImported} />
      {#if status?.connected}
        <div class="toolbar">
          <input type="search" placeholder="Find a playlist…" aria-label="Find a playlist on Spotify" bind:value={filter} />
          <button class="small" disabled={loadingRemote} onclick={loadRemote}>{loadingRemote ? 'Loading…' : 'Reload'}</button>
          <span class="spacer"></span>
          <button class="primary" disabled={!picked.size} onclick={importPicked}>
            Import {picked.size ? picked.size : ''} selected
          </button>
        </div>
        {#if remoteError}<p class="error">{remoteError}</p>{/if}
        {#if remote}
          <div class="remote">
          <table class="plain">
            <thead><tr><th><span class="sr-only">Cover</span></th><th>Playlist</th><th>By</th><th class="num">Songs</th><th>In Cratewise</th></tr></thead>
            <tbody>
              {#each shown as p (p.id)}
                <tr class={{ sel: picked.has(p.id) }}>
                  <td><input type="checkbox" checked={picked.has(p.id)} onchange={() => toggle(p.id)} aria-label="Select {p.name}" /></td>
                  <td>
                    {p.name}
                    {#if p.url}<a class="small muted" href={p.url} target="_blank" rel="noreferrer" aria-label="Open {p.name} in Spotify">↗</a>{/if}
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
          </div>
        {/if}
      {/if}
  </section>
  <section>
    <h2>From Rekordbox</h2>
    <p class="muted">Playlists with their folders, and also cue points, loops and beat grids, from the file Rekordbox exports.</p>
    <div class="toolbar"><button onclick={() => showImport(true, 'rekordbox')}><Import size={16} /> Import from Rekordbox…</button></div>
  </section>
  <section>
    <h2>From a CSV file</h2>
      <p class="muted">
        For playlists Spotify doesn't let personal apps read (Discover Weekly and other Spotify-made playlists), or
        lists from elsewhere: a CSV file with artist and title columns, e.g. made with
        <a href="https://exportify.app" target="_blank" rel="noreferrer">Exportify</a>.
      </p>
      <div class="toolbar">
        <input class="sr-only" type="file" aria-label="CSV file" tabindex="-1" accept=".csv,text/csv" bind:this={csvInput}
          onchange={() => (csvFile = csvInput?.files?.[0]?.name ?? '')} />
        <button onclick={() => csvInput?.click()}><FileSpreadsheet size={14} /> {csvFile || 'Choose a CSV file…'}</button>
        <input placeholder="Playlist name (optional)" aria-label="Playlist name" bind:value={csvName} />
        <button onclick={importCsv} disabled={!csvFile}>Import</button>
      </div>
  </section>
{/snippet}

{#if openId}
  <PlaylistView id={openId} onback={close} />
{:else}
<div class="page playlists">
    {#if rekordbox}
      <RekordboxImport onback={(done) => showImport(!done)} onchange={loadImported} />
    {:else if importing}
      <button class="ghost back" onclick={() => showImport(false)}><ArrowLeft size={14} /> All playlists</button>
      <PageHeader title="Import playlists" subtitle="Cratewise looks which of the songs you already have, and which are missing." />
      <div class="ways">
        {@render imports()}
      </div>
    {:else}
    <PageHeader title="Playlists">
      <button onclick={() => showImport(true)}><Import size={16} /> Import…</button>
      <a class="button" href="#/set"><WandSparkles size={16} /> Build a set…</a>
      <button class="primary" onclick={askNewPlaylist}><Plus size={16} /> New playlist</button>
    </PageHeader>

    {#if all?.length}
      <div class="bar">
        <input type="search" placeholder="Find a playlist…" aria-label="Find a playlist" bind:value={search} />
        <Select label="Order" value={order} options={ORDERS} onchange={(v) => remember('playlists.order', v)} />
        <span class="spacer"></span>
        <div class="views" role="group" aria-label="Show as">
          <button class={['icon', { on: !compact }]} aria-pressed={!compact} title="Tiles" aria-label="Tiles" onclick={() => remember('playlists.compact', false)}><LayoutGrid size={15} /></button>
          <button class={['icon', { on: compact }]} aria-pressed={compact} title="List" aria-label="List" onclick={() => remember('playlists.compact', true)}><List size={15} /></button>
        </div>
      </div>
      {#if search.trim() && !listed.length}<p class="muted">No playlist is called that.</p>{/if}
    {/if}

    {#if all}
      {@const own = listed.filter((p) => p.source === 'own')}
      {@const rest = listed.filter((p) => p.source !== 'own')}
      {#if own.length || !search.trim()}
        <Section id="playlists.own" title="Your playlists" count={own.length} force={!!search.trim()}>
          {#if own.length}{@render group('own', own)}
          {:else}
            <EmptyState icon={ListMusic} title="No playlists of your own yet" text="Make one here, or select songs in the Library and press P. An imported playlist can be copied into your own, too.">
              {#if !imported.length}<button class="primary" onclick={askNewPlaylist}><Plus size={16} /> New playlist</button><button onclick={() => showImport(true)}><Import size={16} /> Import from Spotify or a file…</button>{/if}
            </EmptyState>
          {/if}
        </Section>
      {/if}
      {#if rest.length}
        <Section id="playlists.imported" title="Imported" count={rest.length} force={!!search.trim()}>
          {#snippet actions()}
            {#if imported.some((p) => p.source !== 'csv')}
              <button class="small" onclick={refreshAll} title="Get changes from Spotify (only changed playlists are fetched)">Refresh from Spotify</button>
            {/if}
          {/snippet}
          {@render group('imported', rest)}
        </Section>
      {/if}
    {/if}

    {#if !all}<Loading error={listError} onretry={loadImported} height="92px" rows={5} />{/if}
    {/if}
</div>
{/if}
{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}

<style>
  .bar {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-5);
  }
  .bar input {
    width: 260px;
  }
  .views {
    display: flex;
    gap: var(--s-1);
  }
  .views .on {
    background: var(--accent-row);
    color: var(--text);
  }
  .more {
    margin-top: var(--s-6);
  }
  .lines {
    table-layout: fixed;
  }
  table.lines td,
  table.lines th {
    padding: var(--s-2) var(--s-4);
  }
  .lines .num {
    width: 6rem;
  }
  .lines .link {
    color: var(--text);
    text-decoration: none;
  }
  .lines .link:hover {
    text-decoration: underline;
  }
  table.lines .when {
    width: 9rem;
    text-align: right;
  }
  .lines .cover {
    width: 14rem;
  }
  table.lines .end {
    width: 3.5rem;
    text-align: right;
  }
  .who .link {
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .remote {
    max-height: 60vh;
    overflow: auto;
  }
  .back {
    margin: 0 0 var(--s-5) calc(var(--s-5) * -1);
  }
  .ways {
    display: grid;
    gap: var(--s-9);
    max-width: 860px;
  }
  .ways h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-4);
  }
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(188px, 1fr));
    gap: var(--s-7) var(--s-6);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* The whole tile opens the playlist: the name's button is stretched over it. The play and
     "more" buttons lie above that. */
  .pl {
    position: relative;
    min-width: 0;
  }
  .open::after,
  .open-row::after {
    content: '';
    position: absolute;
    inset: 0;
    border-radius: var(--radius-lg);
  }
  .open:focus-visible,
  .open-row:focus-visible {
    outline: none;
  }
  .open:focus-visible::after,
  .open-row:focus-visible::after {
    outline: 2px solid var(--accent);
    outline-offset: 4px;
  }
  .lines tbody tr {
    position: relative;
    cursor: pointer;
  }
  .open-row:focus-visible::after {
    outline-offset: -2px;
  }
  .mini,
  .lines .end button,
  .body .icon {
    position: relative;
    z-index: 1;
  }
  .cover {
    position: relative;
  }
  .listen {
    position: absolute;
    left: var(--s-4);
    bottom: var(--s-4);
    z-index: 1;
    width: 48px;
    height: 48px;
    padding: 0;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
    transition:
      opacity var(--fast) var(--ease),
      background var(--fast) var(--ease);
  }
  .listen:hover:not(:disabled) {
    background: var(--accent);
    color: var(--accent-text);
  }
  .pl:hover .listen,
  .pl:focus-within .listen {
    opacity: 1;
  }
  @media (hover: none) {
    .listen {
      opacity: 1;
    }
  }
  .pl:hover .open {
    text-decoration: underline;
  }
  .img {
    display: block;
    width: 100%;
    aspect-ratio: 1;
    object-fit: cover;
    border-radius: var(--radius-lg);
  }
  .none {
    display: grid;
    place-items: center;
    color: var(--faint);
    background: var(--surface-2);
  }
  .shape {
    height: 28px;
    margin: var(--s-4) 0 var(--s-1);
  }
  .body {
    display: flex;
    align-items: center;
  }
  .open {
    display: block;
    flex: 1;
    min-width: 0;
    padding: 0;
    overflow: hidden;
    background: none;
    font-size: var(--t-3);
    font-weight: 600;
    text-align: left;
    text-overflow: ellipsis;
  }
  .open:hover:not(:disabled) {
    background: none;
    text-decoration: underline;
  }
  .facts {
    margin-bottom: var(--s-3);
    overflow: hidden;
    color: var(--muted);
    font-size: var(--t-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .who {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .mini {
    flex: none;
    width: 32px;
  }
  .mini .img {
    border-radius: var(--radius-sm);
  }
  .lines .en {
    width: 9rem;
  }
  .toolbar {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    margin: var(--s-4) 0;
    flex-wrap: wrap;
  }
  .spacer {
    flex: 1;
  }
  table.plain .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  tr.sel td {
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
</style>
