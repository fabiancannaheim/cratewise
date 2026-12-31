<script lang="ts">
  import { toast } from '../lib/toast.svelte'
  import { onMount, tick } from 'svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import { COLUMN_BY_ID, COLUMNS, DEFAULT_VISIBLE, dimColumn, hasOwnColumn, LAYOUT_VERSION, upgradeLayout, type ColumnLayout } from '../lib/columns'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { ask } from '../lib/ask.svelte'
  import { facets, loadFacets } from '../lib/facets.svelte'
  import { GROUPS, loadDims, usable } from '../lib/space/dims.svelte'
  import { overlayOpen, ui } from '../lib/ui.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { openCues } from '../lib/cues.svelte'
  import { navigate, replaceParams, route } from '../lib/router.svelte'
  import ExplorePanel from '../components/ExplorePanel.svelte'
  import FilterBar from '../components/FilterBar.svelte'
  import TrackTable from '../components/TrackTable.svelte'
  import TrackDetail from '../components/TrackDetail.svelte'
  import Splitter from '../components/Splitter.svelte'
  import { paneWidth } from '../lib/panes.svelte'
  import Select from '../components/Select.svelte'
  import Menu, { type MenuItem } from '../components/Menu.svelte'
  import Popover from '../components/Popover.svelte'
  import AddToPlaylist from '../components/AddToPlaylist.svelte'
  import AskAiDialog from '../components/AskAiDialog.svelte'
  import EditDialog from '../components/EditDialog.svelte'
  import GenreDialog from '../components/GenreDialog.svelte'
  import TagDialog from '../components/TagDialog.svelte'
  import { EDITED } from '../lib/values'
  import { play, player } from '../lib/player.svelte'
  import {
    Archive, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Bookmark, ChartNoAxesCombined, ClipboardCopy, Columns3, Disc3, Ellipsis, MapPin, ChartNetwork, Mountain, EyeOff, FolderOpen, ListChecks, ListPlus, Network, PanelRight,
    PanelsTopLeft, Pencil, Play, RotateCw, Rows3, ScanSearch, Sparkles, Trash2, Tag} from '@lucide/svelte'

  type SavedView = { name: string; query: string }

  let layout = $state<ColumnLayout>({ visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION })
  let saved = $state<SavedView[]>([])
  let selected = $state(new Set<number>())
  let total = $state(0)
  let counted = $state(false) // the number is known
  let reload = $state(0)
  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  let editIds = $state<number[] | null>(null)
  let genreIds = $state<number[] | null>(null)
  let tagIds = $state<number[] | null>(null)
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
  // In the Explore view there is no list to count the songs.
  $effect(() => {
    if (facets.now && !facets.loading) total = facets.now.total
  })
  void loadDims()
  // Everything songs are measured by can be a column too. The one the list is sorted by is always there.
  const dimColumns = $derived(new Map(usable().filter((d) => !hasOwnColumn(d.key)).map((d) => [`dim_${d.key}`, dimColumn(d)])))
  const columnOf = (id: string) => COLUMN_BY_ID.get(id) ?? dimColumns.get(id)
  const guest = $derived(dimColumns.has(sort) && !layout.visible.includes(sort) ? [sort] : [])
  const columns = $derived([...layout.visible, ...guest].map(columnOf).filter((c) => c !== undefined))
  const moreDims = $derived([...dimColumns.values()].filter((c) => !layout.visible.includes(c.id)).map((c) => ({ value: c.id, label: c.label, group: GROUPS[usable().find((d) => d.key === c.dim)!.group] })))

  // What is changed before the kept columns and views have arrived shows at once, and is then
  // done again on top of them: the late answer neither undoes it nor gets lost.
  let early: { key: Kept; change: () => void }[] | null = []
  let asking = false
  type Kept = 'library_columns' | 'saved_filters'
  const keep = (key: Kept) => void api.put(`/api/ui-settings/${key}`, key === 'saved_filters' ? saved : layout).catch(() => {})
  function edit(key: Kept, change: () => void) {
    change()
    if (!early) return keep(key)
    early.push({ key, change })
    void loadKept()
  }
  async function loadKept() {
    if (asking) return
    asking = true
    try {
      const s = await api.get<Record<string, unknown>>('/api/ui-settings')
      const cols = s.library_columns as ColumnLayout | undefined
      const changed = new Set<Kept>()
      layout = cols?.visible?.length ? upgradeLayout(cols) : { visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION }
      if (cols?.visible?.length && cols.v !== LAYOUT_VERSION) changed.add('library_columns')
      saved = (s.saved_filters as SavedView[] | undefined) ?? []
      for (const e of early ?? []) {
        e.change()
        changed.add(e.key)
      }
      early = null
      changed.forEach(keep)
    } catch {
      // Asked again with the next change; until then nothing is written over what is kept.
    } finally {
      asking = false
    }
  }

  onMount(() => {
    void loadKept()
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
    if (id !== undefined && id !== playing && playing === detailId && playing !== undefined) showSong(id)
    playing = id
  })
  $effect(() => {
    ui.deck = panel && !many ? shownId : null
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
  let view = $state<View>((localStorage.getItem(VIEW_KEY) as View | null) ?? 'list')
  // The song panel: the song the list stands on, or the first one.
  let table = $state<TrackTable>()
  let first = $state<Track | undefined>()
  let current = $state<Track | undefined>()
  const PANEL_KEY = 'cratewise.library-panel'
  let panel = $state(localStorage.getItem(PANEL_KEY) !== 'off')
  function setPanel(on: boolean) {
    panel = on
    localStorage.setItem(PANEL_KEY, on ? 'on' : 'off')
    if (!on) table?.focus()
  }
  const shownId = $derived(detailId ?? (view === 'explore' ? null : (first?.id ?? null)))
  const many = $derived(selected.size > 1 && view !== 'explore')
  const beside = $derived(many || (panel && shownId !== null))
  function step(by: 1 | -1) {
    const was = player.playing && player.track?.id === shownId
    const t = table?.step(by)
    if (t && was && player.track?.id !== t.id) play(t, { list: table?.neighbours })
  }
  function toPanel(t: Track) {
    openDetail(t)
    setPanel(true)
    void tick().then(() => document.querySelector<HTMLElement>('.side h2')?.focus())
  }
  function mixesWith(t: Track) {
    if (!t.bpm || !t.key_camelot) return
    const next = new URLSearchParams({ compatible_with: t.key_camelot, bpm_min: (t.bpm * 0.97).toFixed(1), bpm_max: (t.bpm * 1.03).toFixed(1), track: String(t.id) })
    setParams(next)
  }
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
      // Of a measured value the most is what one looks for.
      if (s.startsWith('dim_')) next.set('desc', 'true')
      else next.delete('desc')
    }
    replaceParams(next)
  }

  function openDetail(t: Track | null) {
    const next = new URLSearchParams(params)
    current = t ?? undefined
    if (t) next.set('track', String(t.id))
    else next.delete('track')
    if (next.toString() !== params.toString()) replaceParams(next)
  }

  /** Only the number is known: the panel loads the rest. */
  function showSong(id: number) {
    openDetail({ id } as Track)
    current = undefined
  }

  function onresize(id: string, width?: number) {
    edit('library_columns', () => {
      const { [id]: _, ...rest } = layout.widths
      layout.widths = width ? { ...rest, [id]: Math.round(width) } : rest
    })
  }

  function toggleColumn(id: string) {
    const on = !layout.visible.includes(id)
    edit('library_columns', () => {
      const rest = layout.visible.filter((c) => c !== id)
      if (!on) layout.visible = rest
      else if (rest.length === layout.visible.length) layout.visible = [...rest, id]
    })
  }

  function moveColumn(id: string, by: number) {
    edit('library_columns', () => {
      const v = [...layout.visible]
      const i = v.indexOf(id)
      const j = i + by
      if (i < 0 || j < 0 || j >= v.length) return
      ;[v[i], v[j]] = [v[j], v[i]]
      layout.visible = v
    })
  }

  /** The table shows only the columns it knows; the others keep their place at the end. */
  function onmove(ids: string[]) {
    edit('library_columns', () => {
      layout.visible = [...ids, ...layout.visible.filter((id) => !ids.includes(id))]
    })
  }

  let headMenu = $state.raw<{ x: number; y: number; items: MenuItem[] } | null>(null)
  function columnMenu(at: { x: number; y: number }, id: string) {
    const i = layout.visible.indexOf(id)
    headMenu = {
      ...at,
      items: [
        { label: 'Move to the left', icon: ArrowLeft, onclick: () => moveColumn(id, -1), disabled: i <= 0 },
        { label: 'Move to the right', icon: ArrowRight, onclick: () => moveColumn(id, 1), disabled: i < 0 || i === layout.visible.length - 1 },
        i < 0
          ? { label: 'Keep this column', icon: Columns3, onclick: () => toggleColumn(id) }
          : { label: 'Hide this column', icon: EyeOff, onclick: () => toggleColumn(id), disabled: layout.visible.length === 1 },
        'separator',
        { label: 'Usual width', icon: Columns3, onclick: () => onresize(id) },
      ],
    }
  }

  function resetColumns() {
    edit('library_columns', () => {
      layout = { visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION }
    })
  }

  async function saveView() {
    const name = await ask({
      title: 'Save this view',
      text: 'Keeps the filters you have set now, to come back to later.',
      action: 'Save view',
      input: { label: 'Name', placeholder: 'Peak time 124–128' },
    })
    if (!name) return
    const view = { name, query }
    edit('saved_filters', () => {
      saved = [...saved.filter((s) => s.name !== name), view]
    })
  }

  function openView(view: SavedView) {
    const next = new URLSearchParams(view.query)
    if (params.has('sort')) next.set('sort', sort)
    if (desc) next.set('desc', 'true')
    setParams(next)
  }

  function deleteView(name: string) {
    edit('saved_filters', () => {
      saved = saved.filter((s) => s.name !== name)
    })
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
      toast(`Re-analysis of ${selected.size} song${selected.size === 1 ? '' : 's'} queued.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function identifyOnline() {
    try {
      // These files are looked up again, unless the user already decided on them.
      await api.post('/api/jobs', { kind: 'identify', params: { track_ids: [...selected], again: true } })
      toast(`Identifying ${selected.size} song${selected.size === 1 ? '' : 's'} online…`)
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

  function openMenu(at: { x: number; y: number }, t: Track) {
    const n = selected.size
    const many = n > 1 ? ` (${n.toLocaleString()})` : ''
    menu = {
      ...at,
      items: [
        { label: 'Play', icon: Play, hint: 'Space', onclick: () => play(t) },
        { label: 'Show details', icon: PanelRight, hint: 'Enter', onclick: () => toPanel(t) },
        { label: 'Open the album', icon: Disc3, disabled: n !== 1 || !t.album, onclick: () => navigate('album', { of: String(t.id) }) },
        { label: `Select all ${total.toLocaleString()}`, icon: ListChecks, hint: 'Ctrl A', disabled: n >= total, onclick: selectAll },
        { label: 'Show in folder', icon: FolderOpen, disabled: n !== 1, onclick: revealFirst },
        'separator',
        { label: `Add to playlist…${many}`, icon: ListPlus, hint: 'P', onclick: () => (listIds = [...selected]) },
        { label: `Set cues${many}`, icon: MapPin, hint: 'C', onclick: () => openCues(t.id, [...selected]) },
        { label: 'Its anatomy: every attribute', icon: ChartNetwork, disabled: n !== 1, onclick: () => navigate('anatomy', { song: String(t.id) }) },
        { label: 'See it as a landscape', icon: Mountain, disabled: n !== 1, onclick: () => navigate('sound', { id: String(t.id) }) },
        { label: `Edit details…${many}`, icon: Pencil, hint: 'E', onclick: () => (editIds = [...selected]) },
        { label: `Set genre…${many}`, icon: Network, hint: 'G', onclick: () => (genreIds = [...selected]) },
        { label: `Your tags…${many}`, icon: Tag, hint: 'T', onclick: () => (tagIds = [...selected]) },
        { label: `Copy path${n > 1 ? 's' : ''}${many}`, icon: ClipboardCopy, onclick: copyPaths },
        { label: `Analyze again${many}`, icon: RotateCw, onclick: reanalyze },
        { label: `Identify online${many}`, icon: ScanSearch, onclick: identifyOnline },
        { label: `Ask AI about missing facts…${many}`, icon: Sparkles, onclick: () => (aiIds = [...selected]) },
        'separator',
        {
          label: `Move to quarantine…${many}`,
          icon: Archive,
          danger: true,
          onclick: () => quarantineTracks([...selected], gone),
        },
      ],
    }
  }

  /** After a move to quarantine: those songs are not in the list any more. */
  function gone() {
    selected = new Set()
    reload++
  }

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || editIds || genreIds || tagIds || aiIds || listIds) return
    const typing = (e.target as HTMLElement).closest('input, select, textarea')
    const inside = !!(e.target as HTMLElement).closest('.side')
    if (e.key === 'Escape' && !typing && (selected.size > 1 || inside)) {
      if (selected.size > 1) selected = new Set(detailId ? [detailId] : [])
      table?.focus()
    }
    if (e.key.toLowerCase() === 'i' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) setPanel(!panel)
    // Space plays the song in the panel (the list and buttons handle it themselves).
    if (e.key === ' ' && !typing && beside && !many && !e.defaultPrevented && !(e.target as HTMLElement).closest('button, a, [role="slider"], [role="grid"]')) {
      e.preventDefault()
      const t = current?.id === shownId ? current : first?.id === shownId ? first : undefined
      if (t) play(t, { list: table?.neighbours })
      else document.querySelector<HTMLElement>('.side .go')?.click()
    }
    if ((e.key === 'e' || e.key === 'E') && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      editIds = [...selected]
    }
    if ((e.key === 'g' || e.key === 'G') && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      genreIds = [...selected]
    }
    if (e.key.toLowerCase() === 't' && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      tagIds = [...selected]
    }
    if (e.key.toLowerCase() === 'c' && selected.size && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      openCues([...selected][0], [...selected])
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

<svelte:window onkeydowncapture={keydown} />

<h1 class="sr-only">Library</h1>
<div class={['library', view]}>
  <header>
    <FilterBar {params} onchange={setParams} {tools} />
  </header>

{#snippet tools()}
    <span class="total">{#if total || counted}<strong class="num">{total.toLocaleString()}</strong> {total === 1 ? 'song' : 'songs'}{/if}</span>
    <div class="seg" role="group" aria-label="View">
      {#each VIEWS as v (v.id)}
        <button aria-pressed={view === v.id} title="{v.hint} (V)" aria-label={v.label} onclick={() => setView(v.id)}><v.icon size={16} /><span>{v.label}</span></button>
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
          <p class="muted">Drag a column’s name in the list to move it.</p>
          {#each layout.visible as id, i (id)}
            {@const name = columnOf(id)?.label ?? 'Not measured here'}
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
          {#if moreDims.length}<Select value="" options={moreDims} label="Add an attribute" placeholder="Add an attribute…" filter wide onchange={toggleColumn} />{/if}
          <button onclick={resetColumns}>Reset columns</button>
        </div>
      {/snippet}
    </Popover>
    <button class="icon" aria-pressed={panel} aria-label="Song panel" title="Show or hide the song panel (I)" onclick={() => setPanel(!panel)}><PanelRight size={17} /></button>
{/snippet}

  {#if view === 'split'}
    <ExplorePanel {params} {query} {reload} update={change} onopen={showSong} />
  {/if}

  <div class={['desk', { beside }]} style:--side={paneWidth('song', 'clamp(320px, 26vw, 420px)', 280, 480)}>
  {#if view === 'explore'}
    <ExplorePanel {params} {query} {reload} full update={change} onopen={showSong} />
  {:else}
    <div class="table">
      <TrackTable
        bind:this={table}
        {query}
        {sort}
        {desc}
        {columns}
        widths={layout.widths}
        bind:selected
        {reload}
        activeId={shownId}
        {onsort}
        onopen={openDetail}
        {onresize}
        {onmove}
        oncolumn={(at, c) => columnMenu(at, c.id)}
        ontotal={(n, t) => ((total = n), (first = t), (counted = true))}
        onplay={toPanel}
        onadd={(t) => (listIds = selected.has(t.id) ? [...selected] : [t.id])}
        onmenu={openMenu}
        onreset={() => setParams(new URLSearchParams())}
      />
    </div>
  {/if}

  {#if beside}<Splitter name="song" label="Width of the song panel" sizes="after" min={280} rest={480} />{/if}
  {#if many}
    <section class="side many" aria-label="Selected songs">
      <h2 tabindex="-1"><span class="num">{selected.size.toLocaleString()}</span> songs selected</h2>
      <p class="muted">What you choose here is done for all of them.</p>
      <button class="primary big" onclick={() => (listIds = [...selected])}><ListPlus size={18} /> Add to a playlist… <kbd>P</kbd></button>
      <button class="big" onclick={() => (editIds = [...selected])}><Pencil size={18} /> Edit details… <kbd>E</kbd></button>
      <button class="big" onclick={() => (genreIds = [...selected])}><Network size={18} /> Set the genre… <kbd>G</kbd></button>
      <button class="big" onclick={() => (tagIds = [...selected])}><Tag size={18} /> Your tags… <kbd>T</kbd></button>
      <button class="big" onclick={() => quarantineTracks([...selected], gone)}><Archive size={18} /> Move to quarantine…</button>
      <h3>Rarely needed</h3>
      <button class="ghost" onclick={reanalyze}><RotateCw size={16} /> Analyze again</button>
      <button class="ghost" onclick={identifyOnline}><ScanSearch size={16} /> Identify online</button>
      <button class="ghost" onclick={() => (aiIds = [...selected])}><Sparkles size={16} /> Ask AI about missing facts…</button>
      <button class="ghost" onclick={copyPaths}><ClipboardCopy size={16} /> Copy paths</button>
      <div class="end">
        {#if selected.size < total}<button onclick={selectAll}>Select all {total.toLocaleString()} <kbd>Ctrl A</kbd></button>{/if}
        <button class="ghost" onclick={() => ((selected = new Set()), table?.focus())}>Clear the selection</button>
      </div>
    </section>
  {:else if beside && shownId !== null}
    <div class="side">
      <TrackDetail trackId={shownId} row={current?.id === shownId ? current : first} {reload} neighbours={table?.neighbours}
        onclose={() => (view === 'explore' ? openDetail(null) : setPanel(false))} onopen={showSong} onstep={table ? step : undefined} onmixes={mixesWith}>
        {#snippet actions(t)}
          <button onclick={() => (listIds = [t.id])} title="P"><ListPlus size={16} /> Add to playlist</button>
          <button onclick={() => (editIds = [t.id])} title="E"><Pencil size={16} /> Edit</button>
          <button onclick={() => openCues(t.id)} title="C"><MapPin size={16} /> Set cues</button>
          <button onclick={() => navigate('sound', { id: String(t.id) })} title="The whole song as a landscape of its sound"><Mountain size={16} /> Landscape</button>
          <button class="icon" aria-label="More for this song" title="More" onclick={(e) => ((selected = new Set([t.id])), openMenu({ x: e.clientX, y: e.clientY }, t))}><Ellipsis size={18} /></button>
        {/snippet}
      </TrackDetail>
    </div>
  {/if}
  </div>
</div>

{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
{#if headMenu}<Menu {...headMenu} onclose={() => (headMenu = null)} />{/if}
{#if editIds}<EditDialog ids={editIds} onclose={() => (editIds = null)} />{/if}
{#if listIds}<AddToPlaylist ids={listIds} onclose={() => (listIds = null)} />{/if}
{#if aiIds}<AskAiDialog ids={aiIds} onclose={() => (aiIds = null)} />{/if}
{#if tagIds}<TagDialog ids={tagIds} onclose={() => (tagIds = null)} />{/if}
{#if genreIds}<GenreDialog ids={genreIds} onclose={() => (genreIds = null)} />{/if}

<style>
  .library {
    height: 100%;
    display: flex;
    flex-direction: column;
  }
  header {
    flex: none;
  }
  .desk {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
  }
  .desk.beside {
    grid-template-columns: minmax(0, 1fr) 1px var(--side);
  }
  .side {
    min-width: 0;
    min-height: 0;
    container: song / size;
  }
  .many {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    padding: var(--s-7) var(--s-6);
    overflow: auto;
    background: var(--surface);
  }
  .many > * {
    flex-shrink: 0;
    margin: 0;
  }
  .many button {
    justify-content: flex-start;
  }
  .many kbd {
    margin-left: auto;
  }
  .many h2 {
    font-size: var(--t-5);
    outline: none;
  }
  .many h3 {
    margin-top: var(--s-5);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .end {
    display: grid;
    gap: var(--s-3);
    margin-top: auto;
  }
  @media (max-width: 1240px) {
    .seg span {
      display: none;
    }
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
</style>
