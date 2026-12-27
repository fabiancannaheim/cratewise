<script lang="ts">
  // Virtualized track table: only the visible rows exist in the page, and rows are
  // fetched from the server in pages of 200 as you scroll. Works the same for 50 or
  // 50,000 tracks.
  import { api, type Track, type TrackPage } from '../lib/api'
  import type { Column } from '../lib/columns'
  import { play, player, type Neighbours } from '../lib/player.svelte'
  import { ROW as ROWS, ui } from '../lib/ui.svelte'
  import Artwork from './Artwork.svelte'
  import MiniWave from './MiniWave.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import FormatBadge from './FormatBadge.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import QualityIcon from './QualityIcon.svelte'

  let {
    query,
    sort,
    desc,
    columns,
    widths,
    selected = $bindable(new Set<number>()),
    reload = 0,
    activeId = null,
    onsort,
    onopen,
    onresize,
    ontotal,
    onmenu,
    onreset,
  }: {
    query: string
    sort: string
    desc: boolean
    columns: Column[]
    widths: Record<string, number>
    selected?: Set<number>
    reload?: number
    activeId?: number | null
    onsort: (sort: string) => void
    onopen: (t: Track) => void
    onresize: (id: string, width: number) => void
    ontotal?: (n: number) => void
    /** Right-click on a row (after making sure it is selected). */
    onmenu?: (e: MouseEvent, t: Track) => void
    onreset?: () => void
  } = $props()

  const ROW = $derived(ROWS[ui.density])
  const SCALE = $derived({ comfortable: 1.16, cozy: 1.06, compact: 1 }[ui.density]) // default widths follow the text
  /** More than the sort order narrows the list. */
  const filtered = $derived([...new URLSearchParams(query).keys()].some((k) => k !== 'sort' && k !== 'order'))
  const PAGE = 200
  const OVERSCAN = 15
  const PLAY_W = 40

  let pages = new Map<number, Track[]>()
  let loading = new Set<number>()
  let generation = 0
  let version = $state(0)
  let total = $state(0)
  let error = $state<string | null>(null)
  let scrollTop = $state(0)
  let height = $state(600)
  let cursor = $state(-1) // keyboard position
  let anchor = -1 // for shift-click ranges
  let viewport: HTMLDivElement | undefined = $state()

  let space = $state(0)
  // Title takes the room that is left, until the user sets its width.
  const spare = $derived(
    widths.title ? 0 : Math.max(0, space - PLAY_W - columns.reduce((s, c) => s + (widths[c.id] ?? c.width * SCALE), 0)),
  )
  function width(c: Column): number {
    return (widths[c.id] ?? c.width * SCALE) + (c.id === 'title' ? spare : 0)
  }
  const totalWidth = $derived(PLAY_W + columns.reduce((s, c) => s + width(c), 0))

  async function loadPage(p: number) {
    if (pages.has(p) || loading.has(p)) return
    loading.add(p)
    const gen = generation
    try {
      const sep = query ? '&' : ''
      const data = await api.get<TrackPage>(
        `/api/tracks?${query}${sep}sort=${sort}&desc=${desc}&limit=${PAGE}&offset=${p * PAGE}`,
      )
      if (gen !== generation) return
      pages.set(p, data.items)
      total = data.total
      ontotal?.(data.total)
      error = null
      version++
    } catch (e) {
      if (gen === generation) error = e instanceof Error ? e.message : String(e)
    } finally {
      loading.delete(p)
    }
  }

  // New filter/sort: start over at the top (and forget the selection: those rows may
  // not be in the new list).
  $effect(() => {
    void [query, sort, desc, reload]
    selected = new Set()
    generation++
    pages = new Map()
    loading = new Set()
    cursor = -1
    if (viewport) viewport.scrollTop = 0
    scrollTop = 0
    loadPage(0)
  })

  const first = $derived(Math.max(0, Math.floor(scrollTop / ROW) - OVERSCAN))
  const last = $derived(Math.min(total, Math.ceil((scrollTop + height) / ROW) + OVERSCAN))

  $effect(() => {
    void version
    if (total === 0) return
    for (let p = Math.floor(first / PAGE); p <= Math.floor(Math.max(first, last - 1) / PAGE); p++) loadPage(p)
  })

  function rowAt(i: number): Track | undefined {
    return pages.get(Math.floor(i / PAGE))?.[i % PAGE]
  }

  /** Previous / next in this list, for the player. */
  const neighbours: Neighbours = (id, step) => {
    for (const [p, rows] of pages) {
      const k = rows.findIndex((r) => r.id === id)
      if (k >= 0) return rowAt(p * PAGE + k + step)
    }
    return undefined
  }

  const rows = $derived.by(() => {
    void version
    const out: { i: number; t: Track | undefined }[] = []
    for (let i = first; i < last; i++) out.push({ i, t: rowAt(i) })
    return out
  })

  function click(e: MouseEvent, i: number, t: Track) {
    const next = new Set(selected)
    if (e.shiftKey && anchor >= 0) {
      const [a, b] = anchor < i ? [anchor, i] : [i, anchor]
      if (!(e.ctrlKey || e.metaKey)) next.clear()
      for (let k = a; k <= b; k++) {
        const r = rowAt(k)
        if (r) next.add(r.id)
      }
    } else if (e.ctrlKey || e.metaKey) {
      if (next.has(t.id)) next.delete(t.id)
      else next.add(t.id)
      anchor = i
    } else {
      next.clear()
      next.add(t.id)
      anchor = i
    }
    cursor = i
    selected = next
  }

  function contextmenu(e: MouseEvent, i: number, t: Track) {
    if (!onmenu) return
    e.preventDefault()
    if (!selected.has(t.id)) {
      selected = new Set([t.id])
      anchor = i
    }
    cursor = i
    onmenu(e, t)
  }

  function moveCursor(to: number) {
    if (total === 0) return
    cursor = Math.max(0, Math.min(total - 1, to))
    anchor = cursor
    const t = rowAt(cursor)
    if (t) selected = new Set([t.id])
    if (!viewport) return
    const top = cursor * ROW
    if (top < viewport.scrollTop) viewport.scrollTop = top
    else if (top + ROW > viewport.scrollTop + height - ROW) viewport.scrollTop = top - height + 2 * ROW
  }

  function keydown(e: KeyboardEvent) {
    const pageRows = Math.max(1, Math.floor(height / ROW) - 2)
    const moves: Record<string, number> = {
      ArrowDown: cursor + 1,
      ArrowUp: cursor - 1,
      PageDown: cursor + pageRows,
      PageUp: cursor - pageRows,
      Home: 0,
      End: total - 1,
    }
    if (e.key in moves) {
      e.preventDefault()
      moveCursor(moves[e.key])
      return
    }
    const t = cursor >= 0 ? rowAt(cursor) : undefined
    if (!t) return
    if (e.key === 'Enter') {
      e.preventDefault()
      onopen(t)
    } else if (e.key === ' ') {
      e.preventDefault()
      play(t, { list: neighbours })
    }
  }

  // Column resizing by dragging the header edge.
  let drag: { id: string; startX: number; startW: number } | null = null
  let liveWidths = $state<Record<string, number>>({})
  function startResize(e: PointerEvent, c: Column) {
    e.preventDefault()
    e.stopPropagation()
    drag = { id: c.id, startX: e.clientX, startW: width(c) }
    ;(e.target as HTMLElement).setPointerCapture(e.pointerId)
  }
  function moveResize(e: PointerEvent) {
    if (!drag) return
    liveWidths = { [drag.id]: Math.max(40, drag.startW + e.clientX - drag.startX) }
  }
  function endResize() {
    if (drag && liveWidths[drag.id]) onresize(drag.id, liveWidths[drag.id])
    drag = null
    liveWidths = {}
  }
  const w = (c: Column) => liveWidths[c.id] ?? width(c)
</script>

<div class="box">
<div
  class="viewport"
  bind:this={viewport}
  bind:clientHeight={height}
  bind:clientWidth={space}
  onscroll={(e) => (scrollTop = (e.target as HTMLElement).scrollTop)}
  tabindex="0"
  role="grid"
  aria-rowcount={total}
  onkeydown={keydown}
>
  <div class="head" style="width: {totalWidth}px" role="row">
    <div class="cell play" style="width: {PLAY_W}px" role="columnheader"><span class="sr-only">Play</span></div>
    {#each columns as c (c.id)}
      <div
        class={['cell th', { right: c.align === 'right', center: c.align === 'center' }]}
        style="width: {w(c)}px"
        role="columnheader"
        aria-sort={sort === c.sort ? (desc ? 'descending' : 'ascending') : 'none'}
      >
        {#if c.sort}
          <button class="sortbtn" tabindex="-1" onclick={() => c.sort && onsort(c.sort)}
            >{c.label}{#if sort === c.sort}<span class="arrow">{desc ? '▼' : '▲'}</span>{/if}</button
          >
        {:else}
          <span>{c.kind === 'art' ? '' : c.label}</span>
        {/if}
        <span
          class="grip"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize {c.label}"
          onpointerdown={(e) => startResize(e, c)}
          onpointermove={moveResize}
          onpointerup={endResize}
        ></span>
      </div>
    {/each}
  </div>

  <div class="body" style="height: {total * ROW}px; width: {totalWidth}px">
    {#each rows as { i, t } (i)}
      <!-- Keyboard use is handled by the grid itself (arrows, Enter, Space). -->
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus -->
      <div
        class={['row', { now: t && player.track?.id === t.id, odd: i % 2 === 1, sel: t && selected.has(t.id), cursor: i === cursor, active: t && t.id === activeId, gone: t && t.status !== 'present' }]}
        style="transform: translateY({i * ROW}px)"
        role="row"
        aria-rowindex={i + 1}
        onclick={(e) => t && click(e, i, t)}
        ondblclick={() => t && onopen(t)}
        oncontextmenu={(e) => t && contextmenu(e, i, t)}
      >
        {#if t}
          <div class="cell play" style="width: {PLAY_W}px" role="gridcell">
            <button
              class={['playbtn', { playing: player.track?.id === t.id && player.playing }]}
              title="Preview"
              onclick={(e) => (e.stopPropagation(), play(t, { list: neighbours }))}
              ondblclick={(e) => e.stopPropagation()}><PlayIcon playing={player.track?.id === t.id && player.playing} size={15} /></button
            >
          </div>
          {#each columns as c (c.id)}
            <div
              class={['cell', c.id, { right: c.align === 'right', center: c.align === 'center' }]}
              style="width: {w(c)}px"
              role="gridcell"
              title={c.kind ? undefined : c.value(t)}
            >
              {#if c.kind === 'art'}
                <Artwork trackId={t.id} size={ROW - 10} seed={t.artist} radius="var(--radius-sm)" />
              {:else if c.kind === 'wave'}
                <MiniWave trackId={t.id} width={w(c) - 12} />
              {:else if c.kind === 'key'}
                <KeyChip code={t.key_camelot} size="sm" />
              {:else if c.kind === 'energy'}
                <EnergyMeter value={t.energy} />
              {:else if c.kind === 'quality'}
                <QualityIcon verdict={t.quality_verdict} />
              {:else if c.kind === 'format'}
                <FormatBadge ext={t.ext} lossless={t.is_lossless} />
              {:else}
                <span class="clip">{c.value(t)}</span>
              {/if}
            </div>
          {/each}
        {:else}
          <div class="cell ghost" role="gridcell" aria-label="Loading"><i></i></div>
        {/if}
      </div>
    {/each}
  </div>
</div>
  {#if error}
    <div class="msg error">Couldn't load tracks: {error}</div>
  {:else if total === 0 && version > 0}
    <div class="msg">
      <p><strong>No tracks match these filters.</strong></p>
      <p class="muted">Remove one of them above, or start over.</p>
      {#if onreset && query}<button onclick={onreset}>Show the whole library</button>{/if}
    </div>
  {:else if onreset && filtered && total && (total + 4) * ROW < height}
    <p class="end" style:top="{(total + 1.6) * ROW}px">
      That's all {total.toLocaleString()} that match. <button class="link" onclick={onreset}>Show the whole library</button>
    </p>
  {/if}
</div>

<style>
  .box {
    position: relative;
    height: 100%;
    min-height: 0;
  }
  .viewport {
    position: relative;
    overflow: auto;
    scrollbar-gutter: stable; /* the free width is known before the list has rows */
    height: 100%;
    outline: none;
    font-size: var(--t-2);
    background: var(--bg);
  }
  .viewport:focus-visible .cursor {
    outline: 1px solid var(--accent);
    outline-offset: -1px;
  }
  .head {
    position: sticky;
    top: 0;
    z-index: 2;
    display: flex;
    height: var(--control);
    background: var(--bg);
    border-bottom: 1px solid var(--border);
  }
  .th {
    position: relative;
    color: var(--faint);
    font-size: var(--t-2);
    font-weight: 500;
    user-select: none;
  }
  .sortbtn {
    all: unset;
    cursor: pointer;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .sortbtn:hover {
    color: var(--text);
  }
  .arrow {
    margin-left: var(--s-2);
    font-size: var(--t-1);
    color: var(--text);
  }
  .grip {
    position: absolute;
    right: 0;
    top: 0;
    bottom: 0;
    width: 6px;
    cursor: col-resize;
  }
  .grip:hover {
    background: var(--accent-soft);
  }
  .body {
    position: relative;
  }
  .row {
    position: absolute;
    left: 0;
    right: 0;
    height: var(--row);
    display: flex;
    align-items: center;
    color: var(--muted);
    cursor: default;
    user-select: none;
  }
  .row .title,
  .row .bpm {
    color: var(--text);
  }
  .row .title {
    font-weight: 600;
  }
  .row.now .title {
    color: var(--chart-hot);
  }
  .ghost i {
    width: 220px;
    height: 8px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .row.odd {
    background: var(--stripe);
  }
  .row:hover {
    background: var(--surface-2);
  }
  .row.sel {
    background: var(--accent-row);
    color: var(--text);
  }
  .row.sel:hover {
    background: var(--accent-row);
  }
  .row.active {
    box-shadow: inset 3px 0 0 var(--accent);
  }
  .row.gone {
    opacity: 0.5;
  }
  .cell {
    flex: none;
    padding: 0 var(--s-3);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    display: flex;
    align-items: center;
    height: 100%;
  }
  .cell.right {
    justify-content: flex-end;
    font-variant-numeric: tabular-nums;
  }
  .cell.center {
    justify-content: center;
  }
  .cell.play {
    padding: 0;
    justify-content: center;
  }
  .playbtn {
    width: 100%;
    height: 100%;
    min-height: 0;
    border: none;
    background: none;
    padding: 0;
    color: var(--muted);
    font-size: var(--t-2);
    visibility: hidden;
  }
  .row:hover .playbtn,
  .row.sel .playbtn,
  .playbtn.playing {
    visibility: visible;
  }
  .playbtn:hover:not(:disabled) {
    background: none;
    color: var(--text);
  }
  .playbtn.playing {
    color: var(--accent);
  }
  .end {
    position: absolute;
    left: 0;
    right: 0;
    margin: 0;
    text-align: center;
    color: var(--faint);
  }
  .msg {
    position: absolute;
    top: 60px;
    left: 0;
    right: 0;
    text-align: center;
  }
  .msg p {
    margin: 0 0 var(--s-4);
  }
</style>
