<script lang="ts">
  import { onMount } from 'svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import { COLUMN_BY_ID, COLUMNS, DEFAULT_VISIBLE, type ColumnLayout } from '../lib/columns'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import FilterBar from '../components/FilterBar.svelte'
  import TrackTable from '../components/TrackTable.svelte'
  import TrackDetail from '../components/TrackDetail.svelte'

  type SavedView = { name: string; query: string }

  let layout = $state<ColumnLayout>({ visible: DEFAULT_VISIBLE, widths: {} })
  let saved = $state<SavedView[]>([])
  let selected = $state(new Set<number>())
  let total = $state(0)
  let reload = $state(0)
  let message = $state<string | null>(null)
  let chooserOpen = $state(false)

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
        if (cols?.visible?.length) layout = { visible: cols.visible, widths: cols.widths ?? {} }
        saved = (s.saved_filters as SavedView[] | undefined) ?? []
      })
      .catch(() => {})
    return whenJobFinishes(() => reload++)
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
    layout = { visible: DEFAULT_VISIBLE, widths: {} }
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
      message = `Re-analysis of ${selected.size} track${selected.size === 1 ? '' : 's'} queued.`
    } catch (e) {
      message = errorText(e)
    }
  }

  async function copyPaths() {
    try {
      const tracks = await selectedTracks()
      await navigator.clipboard.writeText(tracks.map((t) => t.path).join('\n'))
      message = `Copied ${tracks.length} path${tracks.length === 1 ? '' : 's'}.`
    } catch (e) {
      message = errorText(e)
    }
  }

  async function revealFirst() {
    const [id] = selected
    try {
      await api.post(`/api/tracks/${id}/reveal`)
    } catch (e) {
      message = errorText(e)
    }
  }

  function keydown(e: KeyboardEvent) {
    const typing = (e.target as HTMLElement).closest('input, select, textarea')
    if (e.key === 'Escape' && detailId !== null && !typing) openDetail(null)
    if (e.key === '/' && !typing) {
      e.preventDefault()
      document.getElementById('search')?.focus()
    }
  }

  $effect(() => {
    if (message) {
      const m = message
      const timer = setTimeout(() => message === m && (message = null), 5000)
      return () => clearTimeout(timer)
    }
  })
</script>

<svelte:window onkeydown={keydown} />

<div class={['library', { 'with-detail': detailId !== null }]}>
  <div class="filters">
    <FilterBar {params} onchange={setParams} />
  </div>

  <div class="toolbar">
    <span><strong>{total.toLocaleString()}</strong> tracks</span>
    {#if selected.size}
      <span class="muted">· {selected.size.toLocaleString()} selected</span>
      <button class="small" onclick={reanalyze}>Re-analyze</button>
      <button class="small" disabled={selected.size !== 1} onclick={revealFirst}>Show in folder</button>
      <button class="small" onclick={copyPaths}>Copy paths</button>
      <button class="small" onclick={() => quarantineTracks([...selected], () => reload++)} title="Move to the quarantine folder (can be undone)"
        >Quarantine…</button
      >
      <button class="small link" onclick={() => (selected = new Set())}>Clear selection</button>
    {/if}
    {#if message}<span class="muted msg">{message}</span>{/if}
    <span class="spacer"></span>
    {#if saved.length}
      <select onchange={openView} aria-label="Saved views">
        <option value="">Saved views…</option>
        {#each saved as v (v.name)}<option value={v.name}>{v.name}</option>{/each}
      </select>
    {/if}
    <button class="small" onclick={saveView} disabled={!query}>Save view</button>
    <div class="chooser-wrap">
      <button class="small" onclick={() => (chooserOpen = !chooserOpen)}>Columns ▾</button>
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
    />
  </div>

  {#if detailId !== null}
    <div class="detail">
      <TrackDetail trackId={detailId} onclose={() => openDetail(null)} />
    </div>
  {/if}
</div>

<style>
  .library {
    display: grid;
    grid-template-columns: 1fr;
    grid-template-rows: auto auto 1fr;
    grid-template-areas: 'filters' 'toolbar' 'table';
    height: 100%;
  }
  .library.with-detail {
    grid-template-columns: 1fr 380px;
    grid-template-areas: 'filters filters' 'toolbar detail' 'table detail';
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
    gap: 0.5rem;
    padding: 0.4rem 1rem;
    min-height: 40px;
  }
  .spacer {
    flex: 1;
  }
  .msg {
    margin-left: 0.5rem;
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
