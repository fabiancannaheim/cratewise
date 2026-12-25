<script lang="ts">
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import { COLUMN_BY_ID, COLUMNS, DEFAULT_VISIBLE, LAYOUT_VERSION, type ColumnLayout } from '../lib/columns'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { overlayOpen } from '../lib/ui.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import FilterBar from '../components/FilterBar.svelte'
  import TrackTable from '../components/TrackTable.svelte'
  import TrackDetail from '../components/TrackDetail.svelte'
  import Menu, { type MenuItem } from '../components/Menu.svelte'
  import EditDialog from '../components/EditDialog.svelte'
  import GenreDialog from '../components/GenreDialog.svelte'
  import { EDITED } from '../lib/values'
  import { play } from '../lib/player.svelte'
  import { Archive, ClipboardCopy, Columns3, FolderOpen, Network, PanelRight, Pencil, Play, RotateCw, Bookmark, ScanSearch } from '@lucide/svelte'

  type SavedView = { name: string; query: string }

  let layout = $state<ColumnLayout>({ visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION })
  let saved = $state<SavedView[]>([])
  let selected = $state(new Set<number>())
  let total = $state(0)
  let reload = $state(0)
  let chooserOpen = $state(false)
  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  let editIds = $state<number[] | null>(null)
  let genreIds = $state<number[] | null>(null)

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
  const columns = $derived(layout.visible.map((id) => COLUMN_BY_ID.get(id)).filter((c) => c !== undefined))

  onMount(() => {
    api
      .get<Record<string, unknown>>('/api/ui-settings')
      .then((s) => {
        const cols = s.library_columns as ColumnLayout | undefined
        if (cols?.visible?.length) {
          layout = { visible: cols.visible, widths: cols.widths ?? {}, v: LAYOUT_VERSION }
          // Layouts saved before the cover column existed get it once (the user can remove it).
          if ((cols.v ?? 1) < 2 && !layout.visible.includes('art')) {
            layout.visible = ['art', ...layout.visible]
            saveLayout()
          }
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

  function saveView() {
    const name = prompt('Name for this view (e.g. "Peak time 124–128")')?.trim()
    if (!name) return
    saved = [...saved.filter((s) => s.name !== name), { name, query }]
    api.put('/api/ui-settings/saved_filters', saved).catch(() => {})
  }

  function openView(e: Event) {
    const sel = e.target as HTMLSelectElement
    const view = saved.find((s) => s.name === sel.value)
    sel.value = ''
    if (!view) return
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

  function openMenu(e: MouseEvent, t: Track) {
    const n = selected.size
    const many = n > 1 ? ` (${n.toLocaleString()})` : ''
    menu = {
      x: e.clientX,
      y: e.clientY,
      items: [
        { label: 'Play', icon: Play, hint: 'Space', onclick: () => play(t) },
        { label: 'Show details', icon: PanelRight, hint: 'Enter', onclick: () => openDetail(t) },
        { label: 'Show in folder', icon: FolderOpen, disabled: n !== 1, onclick: revealFirst },
        'separator',
        { label: `Edit details…${many}`, icon: Pencil, hint: 'E', onclick: () => (editIds = [...selected]) },
        { label: `Set genre…${many}`, icon: Network, hint: 'G', onclick: () => (genreIds = [...selected]) },
        { label: `Copy path${n > 1 ? 's' : ''}${many}`, icon: ClipboardCopy, onclick: copyPaths },
        { label: `Analyze again${many}`, icon: RotateCw, onclick: reanalyze },
        { label: `Identify online${many}`, icon: ScanSearch, onclick: identifyOnline },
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
    if (overlayOpen() || editIds || genreIds) return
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
    if (e.key === '/' && !typing) {
      e.preventDefault()
      document.getElementById('search')?.focus()
    }
  }

</script>

<svelte:window onkeydown={keydown} />

<h1 class="sr-only">Library</h1>
<div class={['library', { 'with-detail': detailId !== null }]}>
  <div class="filters">
    <FilterBar {params} onchange={setParams} />
  </div>

  <div class="toolbar">
    <span><strong>{total.toLocaleString()}</strong> tracks</span>
    {#if selected.size}
      <span class="muted">· {selected.size.toLocaleString()} selected</span>
      <button class="small" onclick={() => (editIds = [...selected])} title="Set artist, label, year … for the selected tracks (E)"
        ><Pencil size={13} /> Edit…</button
      >
      <button class="small" onclick={() => (genreIds = [...selected])} title="Add or rule out a genre for the selected tracks (G)"
        ><Network size={13} /> Genre…</button
      >
      <button class="small" onclick={reanalyze}><RotateCw size={13} /> Re-analyze</button>
      <button class="small" disabled={selected.size !== 1} onclick={revealFirst}><FolderOpen size={13} /> Show in folder</button>
      <button class="small" onclick={copyPaths}><ClipboardCopy size={13} /> Copy paths</button>
      <button class="small" onclick={() => quarantineTracks([...selected], () => reload++)} title="Move to the quarantine folder (can be undone)"
        ><Archive size={13} /> Quarantine…</button
      >
      <button class="small link" onclick={() => (selected = new Set())}>Clear selection</button>
    {/if}
    <span class="spacer"></span>
    {#if saved.length}
      <select onchange={openView} aria-label="Saved views">
        <option value="">Saved views…</option>
        {#each saved as v (v.name)}<option value={v.name}>{v.name}</option>{/each}
      </select>
    {/if}
    <button class="small" onclick={saveView} disabled={!query}><Bookmark size={13} /> Save view</button>
    <div class="chooser-wrap">
      <button class="small" onclick={() => (chooserOpen = !chooserOpen)}><Columns3 size={13} /> Columns</button>
      {#if chooserOpen}
        <div class="chooser card">
          {#each layout.visible as id, i (id)}
            <div class="col">
              <label><input type="checkbox" checked onchange={() => toggleColumn(id)} /> {COLUMN_BY_ID.get(id)?.label}</label>
              <span>
                <button class="small" disabled={i === 0} onclick={() => moveColumn(id, -1)} aria-label="Move up">↑</button>
                <button
                  class="small"
                  disabled={i === layout.visible.length - 1}
                  onclick={() => moveColumn(id, 1)}
                  aria-label="Move down">↓</button
                >
              </span>
            </div>
          {/each}
          <hr />
          {#each COLUMNS.filter((c) => !layout.visible.includes(c.id)) as c (c.id)}
            <div class="col">
              <label><input type="checkbox" onchange={() => toggleColumn(c.id)} /> {c.label}</label>
            </div>
          {/each}
          <hr />
          {#if saved.length}
            <div class="muted small">Saved views</div>
            {#each saved as v (v.name)}
              <div class="col">
                <span>{v.name}</span>
                <button class="small" onclick={() => deleteView(v.name)}>Delete</button>
              </div>
            {/each}
            <hr />
          {/if}
          <button class="small" onclick={resetColumns}>Reset columns</button>
        </div>
      {/if}
    </div>
  </div>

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
    />
  </div>

  {#if detailId !== null}
    <div class="detail">
      <TrackDetail trackId={detailId} onclose={() => openDetail(null)} onopen={(id) => openDetail({ id } as Track)} />
    </div>
  {/if}
</div>

{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
{#if editIds}<EditDialog ids={editIds} onclose={() => (editIds = null)} />{/if}
{#if genreIds}<GenreDialog ids={genreIds} onclose={() => (genreIds = null)} />{/if}

<style>
  .library {
    display: grid;
    grid-template-columns: 1fr;
    grid-template-rows: auto auto 1fr;
    grid-template-areas: 'filters' 'toolbar' 'table';
    height: 100%;
  }
  .library.with-detail {
    grid-template-columns: minmax(0, 1fr) 420px;
    grid-template-areas: 'filters detail' 'toolbar detail' 'table detail';
  }
  .filters {
    grid-area: filters;
    padding: 0.75rem 1rem 0.5rem;
    border-bottom: 1px solid var(--border);
  }
  .toolbar {
    grid-area: toolbar;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.4rem 0.5rem;
    padding: 0.4rem 1rem;
    min-height: 40px;
    white-space: nowrap;
  }
  .spacer {
    flex: 1;
  }
  .table {
    grid-area: table;
    min-height: 0;
    min-width: 0;
    border-top: 1px solid var(--border);
  }
  .detail {
    grid-area: detail;
    min-height: 0;
    min-width: 0;
    box-shadow: -12px 0 32px -16px rgb(0 0 0 / 0.5);
    animation: slide-in var(--slow) var(--ease);
  }
  @keyframes slide-in {
    from {
      transform: translateX(24px);
      opacity: 0;
    }
  }
  .chooser-wrap {
    position: relative;
  }
  .chooser {
    position: absolute;
    right: 0;
    top: calc(100% + 4px);
    z-index: 20;
    width: 260px;
    max-height: 70vh;
    overflow: auto;
    padding: 0.6rem 0.75rem;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
  }
  .col {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.1rem 0;
  }
  .col span {
    display: flex;
    gap: 0.2rem;
  }
  hr {
    border: none;
    border-top: 1px solid var(--border);
    margin: 0.5rem 0;
  }
  .small {
    font-size: 0.85rem;
  }
</style>
