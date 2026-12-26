<script lang="ts">
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import { COLUMN_BY_ID, COLUMNS, DEFAULT_VISIBLE, LAYOUT_VERSION, upgradeLayout, type ColumnLayout } from '../lib/columns'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { ask } from '../lib/ask.svelte'
  import { facets, loadFacets } from '../lib/facets.svelte'
  import { overlayOpen, ui } from '../lib/ui.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import ExplorePanel from '../components/ExplorePanel.svelte'
  import FilterBar from '../components/FilterBar.svelte'
  import TrackTable from '../components/TrackTable.svelte'
  import TrackDetail from '../components/TrackDetail.svelte'
  import Menu, { type MenuItem } from '../components/Menu.svelte'
  import Popover from '../components/Popover.svelte'
  import AddToPlaylist from '../components/AddToPlaylist.svelte'
  import AskAiDialog from '../components/AskAiDialog.svelte'
  import EditDialog from '../components/EditDialog.svelte'
  import GenreDialog from '../components/GenreDialog.svelte'
  import { EDITED } from '../lib/values'
  import { play, player } from '../lib/player.svelte'
  import {
    Archive, ArrowDown, ArrowUp, Bookmark, ChartNoAxesCombined, ClipboardCopy, Columns3, FolderOpen, ListChecks, ListPlus, Network, PanelBottom,
    PanelsTopLeft, Pencil, Play, RotateCw, Rows3, ScanSearch, Sparkles, Trash2, X,
  } from '@lucide/svelte'

  type SavedView = { name: string; query: string }

  let layout = $state<ColumnLayout>({ visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION })
  let saved = $state<SavedView[]>([])
  let selected = $state(new Set<number>())
  let total = $state(0)
  let reload = $state(0)
  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  let editIds = $state<number[] | null>(null)
  let genreIds = $state<number[] | null>(null)
  let listIds = $state<number[] | null>(null)
  let aiIds = $state<number[] | null>(null)

  const params = $derived(route.params)
  const sort = $derived(params.get('sort') ?? 'artist')
  const desc = $derived(params.get('desc') === 'true')
  const detailId = $derived(params.has('track') ? Number(params.get('track')) : null)
  // The API query: everything in the URL except view state.
  const query = $derived.by(() => {
    const q = new URLSearchParams(params)
    for (const k of ['sort', 'desc', 'track']) q.delete(k)
    return q.toString()
  })
  // In the Explore view there is no list to count the tracks.
  $effect(() => {
    if (facets.now && !facets.loading) total = facets.now.total
  })
  const columns = $derived(layout.visible.map((id) => COLUMN_BY_ID.get(id)).filter((c) => c !== undefined))

  onMount(() => {
    api
      .get<Record<string, unknown>>('/api/ui-settings')
      .then((s) => {
        const cols = s.library_columns as ColumnLayout | undefined
        if (cols?.visible?.length) {
          layout = upgradeLayout(cols)
          if (cols.v !== LAYOUT_VERSION) saveLayout()
        }
        saved = (s.saved_filters as SavedView[] | undefined) ?? []
      })
      .catch(() => {})
    const edited = () => reload++
    window.addEventListener(EDITED, edited)
    const stop = whenJobFinishes(() => reload++)
    return () => {
      window.removeEventListener(EDITED, edited)
      stop()
    }
  })

  // The charts follow every filter change, and the library itself when it changes.
  let seen = 0
  $effect(() => {
    const fresh = reload !== seen
    seen = reload
    void loadFacets(query, fresh)
  })
  // The deck follows the player: when the song it shows ends, it shows the next one.
  let playing: number | undefined
  $effect(() => {
    const id = player.track?.id
    if (id !== undefined && id !== playing && playing === detailId && playing !== undefined) openDetail({ id } as Track)
    playing = id
  })
  $effect(() => {
    ui.deck = detailId
    return () => (ui.deck = null)
  })

  // How the page is split: only the list, charts above it, or only charts.
  const VIEWS = [
    { id: 'list', label: 'List', hint: 'Only the list', icon: Rows3 },
    { id: 'split', label: 'Split', hint: 'Charts above the list', icon: PanelsTopLeft },
    { id: 'explore', label: 'Explore', hint: 'Only the charts, with the song map', icon: ChartNoAxesCombined },
  ] as const
  type View = (typeof VIEWS)[number]['id']
  const VIEW_KEY = 'cratewise.library-view'
  let view = $state<View>((localStorage.getItem(VIEW_KEY) as View | null) ?? 'split')
  function setView(v: View) {
    view = v
    localStorage.setItem(VIEW_KEY, v)
  }

  function change(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k)
      else next.set(k, v)
    }
    replaceParams(next)
  }

  function setParams(next: URLSearchParams) {
    replaceParams(next)
  }

  function onsort(s: string) {
    const next = new URLSearchParams(params)
    if (sort === s) next.set('desc', String(!desc))
    else {
      next.set('sort', s)
      next.delete('desc')
    }
    replaceParams(next)
  }

  function openDetail(t: Track | null) {
    const next = new URLSearchParams(params)
    if (t) next.set('track', String(t.id))
    else next.delete('track')
    replaceParams(next)
  }

  function saveLayout() {
    api.put('/api/ui-settings/library_columns', layout).catch(() => {})
  }

  function onresize(id: string, width: number) {
    layout.widths = { ...layout.widths, [id]: Math.round(width) }
    saveLayout()
  }

  function toggleColumn(id: string) {
    layout.visible = layout.visible.includes(id) ? layout.visible.filter((c) => c !== id) : [...layout.visible, id]
    saveLayout()
  }

  function moveColumn(id: string, by: number) {
    const v = [...layout.visible]
    const i = v.indexOf(id)
    const j = i + by
    if (i < 0 || j < 0 || j >= v.length) return
    ;[v[i], v[j]] = [v[j], v[i]]
    layout.visible = v
    saveLayout()
  }

  function resetColumns() {
    layout = { visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION }
    saveLayout()
  }

  async function saveView() {
    const name = await ask({
      title: 'Save this view',
      text: 'Keeps the filters you have set now, to come back to later.',
      action: 'Save view',
      input: { label: 'Name', placeholder: 'Peak time 124–128' },
    })
    if (!name) return
    saved = [...saved.filter((s) => s.name !== name), { name, query }]
    api.put('/api/ui-settings/saved_filters', saved).catch(() => {})
  }

  function openView(view: SavedView) {
    const next = new URLSearchParams(view.query)
    if (params.has('sort')) next.set('sort', sort)
    if (desc) next.set('desc', 'true')
    setParams(next)
  }

  function deleteView(name: string) {
    saved = saved.filter((s) => s.name !== name)
    api.put('/api/ui-settings/saved_filters', saved).catch(() => {})
  }

  async function selectedTracks(): Promise<Track[]> {
    // Selection holds ids; fetch their rows (paths) in pages of 1000.
    const ids = [...selected]
    const out: Track[] = []
    for (let i = 0; i < ids.length; i += 1000) {
      const chunk = ids.slice(i, i + 1000)
      const page = await api.get<TrackPage>('/api/tracks', {
        ids: chunk.map(String),
        status: 'present,missing,unreadable,cloud_only',
        sort: 'path',
        limit: 1000,
      })
      out.push(...page.items)
    }
    return out
  }

  async function reanalyze() {
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { track_ids: [...selected], force: true } })
      toast(`Re-analysis of ${selected.size} track${selected.size === 1 ? '' : 's'} queued.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function identifyOnline() {
    try {
      // These files are looked up again, unless the user already decided on them.
      await api.post('/api/jobs', { kind: 'identify', params: { track_ids: [...selected], again: true } })
      toast(`Identifying ${selected.size} track${selected.size === 1 ? '' : 's'} online…`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function copyPaths() {
    try {
      const tracks = await selectedTracks()
      await navigator.clipboard.writeText(tracks.map((t) => t.path).join('\n'))
      toast(`Copied ${tracks.length} path${tracks.length === 1 ? '' : 's'}.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function revealFirst() {
    const [id] = selected
    try {
      await api.post(`/api/tracks/${id}/reveal`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  /** Every track under the current filters, also those not scrolled to yet. */
  async function selectAll() {
    try {
      const asked = `${query}|${sort}|${desc}`
      const ids = await api.get<number[]>(`/api/tracks/ids?${query}${query ? '&' : ''}sort=${sort}&desc=${desc}`)
      if (asked === `${query}|${sort}|${desc}`) selected = new Set(ids)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  function openMenu(e: MouseEvent, t: Track) {
    const n = selected.size
    const many = n > 1 ? ` (${n.toLocaleString()})` : ''
    menu = {
      x: e.clientX,
      y: e.clientY,
      items: [
        { label: 'Play', icon: Play, hint: 'Space', onclick: () => play(t) },
        { label: 'Show details', icon: PanelBottom, hint: 'Enter', onclick: () => openDetail(t) },
        { label: `Select all ${total.toLocaleString()}`, icon: ListChecks, hint: 'Ctrl A', disabled: n >= total, onclick: selectAll },
        { label: 'Show in folder', icon: FolderOpen, disabled: n !== 1, onclick: revealFirst },
        'separator',
        { label: `Add to playlist…${many}`, icon: ListPlus, hint: 'P', onclick: () => (listIds = [...selected]) },
        { label: `Edit details…${many}`, icon: Pencil, hint: 'E', onclick: () => (editIds = [...selected]) },
        { label: `Set genre…${many}`, icon: Network, hint: 'G', onclick: () => (genreIds = [...selected]) },
        { label: `Copy path${n > 1 ? 's' : ''}${many}`, icon: ClipboardCopy, onclick: copyPaths },
        { label: `Analyze again${many}`, icon: RotateCw, onclick: reanalyze },
        { label: `Identify online${many}`, icon: ScanSearch, onclick: identifyOnline },
        { label: `Ask AI about missing facts…${many}`, icon: Sparkles, onclick: () => (aiIds = [...selected]) },
        'separator',
        {
          label: `Move to quarantine…${many}`,
          icon: Archive,
          danger: true,
          onclick: () => quarantineTracks([...selected], () => reload++),
        },
      ],
    }
  }

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || editIds || genreIds || aiIds || listIds) return
    const typing = (e.target as HTMLElement).closest('input, select, textarea')
    if (e.key === 'Escape' && detailId !== null && !typing) openDetail(null)
    if ((e.key === 'e' || e.key === 'E') && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      editIds = [...selected]
    }
    if ((e.key === 'g' || e.key === 'G') && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      genreIds = [...selected]
    }
    if ((e.key === 'p' || e.key === 'P') && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      listIds = [...selected]
    }
    if ((e.key === 'a' || e.key === 'A') && (e.ctrlKey || e.metaKey) && !typing && view !== 'explore') {
      e.preventDefault()
      selectAll()
    }
    if ((e.key === 'v' || e.key === 'V') && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      setView(VIEWS[(VIEWS.findIndex((v) => v.id === view) + 1) % VIEWS.length].id)
    }
    if (e.key === '/' && !typing) {
      e.preventDefault()
      document.getElementById('search')?.focus()
    }
  }

</script>

<svelte:window onkeydown={keydown} />

<h1 class="sr-only">Library</h1>
<div class={['library', view]}>
  <header>
    <FilterBar {params} onchange={setParams} />
    <span class="total"><strong class="num">{total.toLocaleString()}</strong> {total === 1 ? 'track' : 'tracks'}</span>
    <div class="seg" role="group" aria-label="View">
      {#each VIEWS as v (v.id)}
        <button aria-pressed={view === v.id} title="{v.hint} (V)" aria-label={v.label} onclick={() => setView(v.id)}><v.icon size={15} /></button>
      {/each}
    </div>
    <Popover label="Saved views" align="right" icon>
      {#snippet face()}<span class="tool"><Bookmark size={15} /></span>{/snippet}
      {#snippet children(close)}
        <div class="pop">
          {#each saved as v (v.name)}
            <div class="line">
              <button class="ghost" onclick={() => (openView(v), close())}>{v.name}</button>
              <button class="icon" aria-label="Delete view {v.name}" title="Delete" onclick={() => deleteView(v.name)}><Trash2 size={14} /></button>
            </div>
          {:else}<p class="muted">Save a set of filters to come back to it with one click.</p>{/each}
          <button onclick={() => (close(), saveView())} disabled={!query}>Save the current filters…</button>
        </div>
      {/snippet}
    </Popover>
    <Popover label="Columns" align="right" icon>
      {#snippet face()}<span class="tool"><Columns3 size={15} /></span>{/snippet}
      {#snippet children()}
        <div class="pop">
          {#each layout.visible as id, i (id)}
            {@const name = COLUMN_BY_ID.get(id)?.label}
            <div class="line">
              <label><input type="checkbox" checked onchange={() => toggleColumn(id)} /> {name}</label>
              <button class="icon" disabled={i === 0} onclick={() => moveColumn(id, -1)} aria-label="Move {name} to the left"><ArrowUp size={13} /></button>
              <button class="icon" disabled={i === layout.visible.length - 1} onclick={() => moveColumn(id, 1)} aria-label="Move {name} to the right"><ArrowDown size={13} /></button>
            </div>
          {/each}
          <h2>More columns</h2>
          {#each COLUMNS.filter((c) => !layout.visible.includes(c.id)) as c (c.id)}
            <div class="line"><label><input type="checkbox" onchange={() => toggleColumn(c.id)} /> {c.label}</label></div>
          {/each}
          <button onclick={resetColumns}>Reset columns</button>
        </div>
      {/snippet}
    </Popover>
  </header>

  {#if view !== 'list'}
    <ExplorePanel {params} {query} {reload} full={view === 'explore'} update={change} onopen={(id) => openDetail({ id } as Track)} />
  {/if}

  {#if view !== 'explore'}
    <div class="table">
      <TrackTable
        {query}
        {sort}
        {desc}
        {columns}
        widths={layout.widths}
        bind:selected
        {reload}
        activeId={detailId}
        {onsort}
        onopen={openDetail}
        {onresize}
        ontotal={(n) => (total = n)}
        onmenu={openMenu}
        onreset={() => setParams(new URLSearchParams())}
      />
      {#if selected.size > 1}
        <div class="actions float" role="toolbar" aria-label="Selected tracks">
          <strong class="num">{selected.size.toLocaleString()} selected</strong>
          {#if selected.size < total}<button class="ghost" onclick={selectAll} title="Every track in the list (Ctrl A)">All {total.toLocaleString()}</button>{/if}
          <button class="ghost" onclick={() => (listIds = [...selected])} title="Add to a playlist of your own (P)"><ListPlus size={14} /> Playlist…</button>
          <button class="ghost" onclick={() => (editIds = [...selected])} title="Set artist, label, year … (E)"><Pencil size={14} /> Edit…</button>
          <button class="ghost" onclick={() => (genreIds = [...selected])} title="Add or rule out a genre (G)"><Network size={14} /> Genre…</button>
          <button class="ghost" onclick={reanalyze}><RotateCw size={14} /> Analyze again</button>
          <button class="ghost" onclick={copyPaths}><ClipboardCopy size={14} /> Copy paths</button>
          <button class="ghost" onclick={() => quarantineTracks([...selected], () => reload++)} title="Move to the quarantine folder (can be undone)"><Archive size={14} /> Quarantine…</button>
          <button class="icon" aria-label="Clear selection" title="Clear selection" onclick={() => (selected = new Set())}><X size={15} /></button>
        </div>
      {/if}
    </div>
  {/if}

  {#if detailId !== null}
    <TrackDetail trackId={detailId} onclose={() => openDetail(null)} onopen={(id) => openDetail({ id } as Track)} />
  {/if}
</div>

{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
{#if editIds}<EditDialog ids={editIds} onclose={() => (editIds = null)} />{/if}
{#if listIds}<AddToPlaylist ids={listIds} onclose={() => (listIds = null)} />{/if}
{#if aiIds}<AskAiDialog ids={aiIds} onclose={() => (aiIds = null)} />{/if}
{#if genreIds}<GenreDialog ids={genreIds} onclose={() => (genreIds = null)} />{/if}

<style>
  .library {
    height: 100%;
    display: flex;
    flex-direction: column;
  }
  header {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--s-4);
    height: var(--bar);
    padding: 0 var(--s-5);
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }
  .total {
    flex: none;
    color: var(--muted);
  }
  .total strong {
    color: var(--text);
    font-weight: 600;
  }
  .tool {
    width: var(--control);
    display: grid;
    place-items: center;
  }
  .table {
    position: relative;
    flex: 1;
    min-height: 0;
  }
  .explore :global(.explore) {
    flex: 1;
    min-height: 0;
  }
  .split :global(.explore) {
    flex: none;
  }
  .pop {
    width: 250px;
    display: grid;
    gap: var(--s-2);
  }
  .pop p {
    margin: 0 0 var(--s-4);
  }
  .pop h2 {
    font-size: var(--t-2);
    color: var(--muted);
    margin: var(--s-4) 0 0;
  }
  .line {
    display: flex;
    align-items: center;
  }
  .line label,
  .line .ghost {
    flex: 1;
    justify-content: flex-start;
    display: flex;
    align-items: center;
    gap: var(--s-4);
    cursor: pointer;
  }
  .actions {
    position: absolute;
    left: 50%;
    bottom: var(--s-6);
    transform: translateX(-50%);
    z-index: 4;
    display: flex;
    align-items: center;
    gap: var(--s-1);
    padding: var(--s-3) var(--s-3) var(--s-3) var(--s-6);
    white-space: nowrap;
  }
  .actions strong {
    margin-right: var(--s-4);
  }
</style>
