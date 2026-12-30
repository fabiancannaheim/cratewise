<script lang="ts">
  // Virtualized track table: only the visible rows exist in the page, and rows are
  // fetched from the server in pages of 200 as you scroll. Works the same for 50 or
  // 50,000 tracks.
  import { untrack } from 'svelte'
  import { api, type Track, type TrackPage } from '../lib/api'
  import type { Column } from '../lib/columns'
  import { play, player, type Neighbours } from '../lib/player.svelte'
  import { ROW as ROWS, ui } from '../lib/ui.svelte'
  import Artwork from './Artwork.svelte'
  import Loading from './Loading.svelte'
  import MiniWave from './MiniWave.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import FormatBadge from './FormatBadge.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import QualityIcon from './QualityIcon.svelte'
  import { Ellipsis, ListPlus } from '@lucide/svelte'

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
    onmove,
    oncolumn,
    ontotal,
    onmenu,
    onadd,
    onplay,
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
    /** The list stands on another row (click or arrow keys). */
    onopen: (t: Track) => void
    /** No width: back to the usual one. */
    onresize: (id: string, width?: number) => void
    /** A column was dragged to another place: the new order. */
    onmove?: (ids: string[]) => void
    /** Right-click on a column's name. */
    oncolumn?: (at: { x: number; y: number }, c: Column) => void
    /** How many there are, and the first of them. */
    ontotal?: (n: number, first: Track | undefined) => void
    /** Right-click on a row, its menu button or the menu key (after making sure it is selected). */
    onmenu?: (at: { x: number; y: number }, t: Track) => void
    onadd?: (t: Track) => void
    /** Enter: go to the song's panel. */
    onplay?: (t: Track) => void
    onreset?: () => void
  } = $props()

  const ROW = $derived(ROWS[ui.density])
  const SCALE = $derived({ comfortable: 1.16, cozy: 1.06, compact: 1 }[ui.density]) // default widths follow the text
  /** More than the sort order narrows the list. */
  const filtered = $derived([...new URLSearchParams(query).keys()].some((k) => k !== 'sort' && k !== 'order'))
  const PAGE = 200
  const OVERSCAN = 15
  // The cover is the play button; without covers there is a column for it.
  const PLAY_W = $derived(columns.some((c) => c.kind === 'art') ? 0 : 40)

  let pages = new Map<number, Track[]>()
  let old = new Map<number, Track[]>() // shown until the fresh rows are there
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
  // The title takes the room that is left, until the user sets its width.
  const wide = $derived(columns.find((c) => c.id === 'song' || c.id === 'title')?.id)
  const spare = $derived(
    !wide || widths[wide] ? 0 : Math.max(0, space - PLAY_W - columns.reduce((s, c) => s + (widths[c.id] ?? c.width * SCALE), 0)),
  )
  function width(c: Column): number {
    return (widths[c.id] ?? c.width * SCALE) + (c.id === wide ? spare : 0)
  }
  const totalWidth = $derived(PLAY_W + columns.reduce((s, c) => s + width(c), 0))

  /** The measured values the columns need. */
  const show = $derived(columns.flatMap((c) => c.dim ?? []).sort().join())

  async function loadPage(p: number) {
    if (pages.has(p) || loading.has(p)) return
    loading.add(p)
    const gen = generation
    try {
      const sep = query ? '&' : ''
      const data = await api.get<TrackPage>(
        `/api/tracks?${query}${sep}sort=${sort}&desc=${desc}&limit=${PAGE}&offset=${p * PAGE}${show && `&show=${show}`}`,
      )
      if (gen !== generation) return
      pages.set(p, data.items)
      total = data.total
      ontotal?.(data.total, pages.get(0)?.[0])
      error = null
      version++
    } catch (e) {
      if (gen === generation) error = e instanceof Error ? e.message : String(e)
    } finally {
      if (gen === generation) loading.delete(p)
    }
  }

  // New filter/sort: start over at the top (and forget the selection: those rows may
  // not be in the new list).
  $effect(() => {
    void [query, sort, desc]
    selected = new Set()
    generation++
    pages = new Map()
    old = new Map()
    loading = new Set()
    cursor = -1
    if (viewport) viewport.scrollTop = 0
    scrollTop = 0
    loadPage(0)
  })

  // Something in the library changed: the same rows again, without losing the place.
  let loaded = 0
  let showed = ''
  $effect(() => {
    const more = show.split(',').some((k) => k && !showed.split(',').includes(k))
    if (reload === loaded && !more) return
    loaded = reload
    showed = show
    generation++
    old = pages
    pages = new Map()
    loading = new Set()
    untrack(() => {
      loadPage(0)
      version++
    })
  })

  const first = $derived(Math.max(0, Math.floor(scrollTop / ROW) - OVERSCAN))
  const last = $derived(Math.min(total, Math.ceil((scrollTop + height) / ROW) + OVERSCAN))

  $effect(() => {
    void version
    if (total === 0) return
    for (let p = Math.floor(first / PAGE); p <= Math.floor(Math.max(first, last - 1) / PAGE); p++) loadPage(p)
  })

  function rowAt(i: number): Track | undefined {
    const p = Math.floor(i / PAGE)
    return (pages.get(p) ?? old.get(p))?.[i % PAGE]
  }

  /** Previous / next in this list, for the player. */
  export const neighbours: Neighbours = (id, step) => {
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

  /** To the previous or next row from the outside; returns it. */
  export function step(by: 1 | -1): Track | undefined {
    void rows
    let from = cursor
    for (const [p, list] of pages) {
      const k = list.findIndex((r) => r.id === activeId)
      if (k >= 0) from = p * PAGE + k
    }
    moveCursor(from + by)
    return rowAt(cursor)
  }
  export function focus() {
    viewport?.focus({ preventScroll: true })
  }

  function range(a: number, b: number, into: Set<number>) {
    for (let k = Math.min(a, b); k <= Math.max(a, b); k++) {
      const r = rowAt(k)
      if (r) into.add(r.id)
    }
  }

  function click(e: MouseEvent, i: number, t: Track) {
    const next = new Set(selected)
    if (e.shiftKey && anchor >= 0) {
      if (!(e.ctrlKey || e.metaKey)) next.clear()
      range(anchor, i, next)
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
    if (next.has(t.id)) onopen(t)
  }

  function openMenu(at: { x: number; y: number }, i: number, t: Track) {
    if (!selected.has(t.id)) {
      selected = new Set([t.id])
      anchor = i
    }
    cursor = i
    onopen(t)
    onmenu?.(at, t)
  }

  function moveCursor(to: number, extend = false) {
    if (total === 0) return
    cursor = Math.max(0, Math.min(total - 1, to))
    if (!extend || anchor < 0) anchor = cursor
    const t = rowAt(cursor)
    const next = new Set<number>()
    range(anchor, cursor, next)
    if (t) selected = next
    if (t) onopen(t)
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
      moveCursor(moves[e.key], e.shiftKey)
      return
    }
    const t = cursor >= 0 ? rowAt(cursor) : undefined
    if (!t) return
    if (e.key === 'Enter') {
      e.preventDefault()
      onplay?.(t)
    } else if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) {
      e.preventDefault()
      const box = viewport!.getBoundingClientRect()
      openMenu({ x: box.left + 80, y: Math.min(box.bottom - 40, box.top + (cursor + 2) * ROW - scrollTop) }, cursor, t)
    } else if (e.key === ' ' && e.ctrlKey) {
      e.preventDefault()
      const next = new Set(selected)
      if (!next.delete(t.id)) next.add(t.id)
      anchor = cursor
      selected = next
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

  // Moving a column: take its name and pull. The column follows the pointer and the others
  // make room at once; the cells read their shift from --m-<id> on the grid.
  let held: { id: string; x: number; scroll: number; pointer: number; at: number } | null = null
  let moving = $state<{ id: string; dx: number; to: number } | null>(null)
  let dropped = false // the click that ends a drag must not sort
  const lefts = $derived.by(() => {
    let x = PLAY_W
    return columns.map((c) => (x += w(c)) - w(c))
  })
  const shifts = $derived.by(() => {
    if (!moving) return ''
    const from = columns.findIndex((c) => c.id === moving!.id)
    const by = w(columns[from])
    return columns
      .map((c, i) => {
        const s = i === from ? moving!.dx : i > from && i <= moving!.to ? -by : i < from && i >= moving!.to ? by : 0
        return `--m-${c.id}:${Math.round(s)}px`
      })
      .join(';')
  })
  function grab(e: PointerEvent, c: Column) {
    dropped = false
    if (e.button !== 0 || !onmove) return
    held = { id: c.id, x: e.clientX, scroll: viewport!.scrollLeft, pointer: e.pointerId, at: e.clientX }
  }
  function pull(e: PointerEvent) {
    if (!held) return
    held.at = e.clientX
    if (!moving) {
      if (Math.abs(e.clientX - held.x) < 5) return
      ;(e.currentTarget as HTMLElement).setPointerCapture(held.pointer)
      follow()
    } else place()
  }
  function place() {
    if (!held) return
    const from = columns.findIndex((c) => c.id === held!.id)
    const by = w(columns[from])
    const dx = Math.max(-lefts[from], Math.min(totalWidth - lefts[from] - by, held.at - held.x + viewport!.scrollLeft - held.scroll))
    const left = lefts[from] + dx
    const mid = (i: number) => lefts[i] + w(columns[i]) / 2
    let to = from
    while (to < columns.length - 1 && left + by > mid(to + 1)) to++
    while (to > 0 && to <= from && left < mid(to - 1)) to--
    moving = { id: held.id, dx, to }
  }
  /** Near the edge the list scrolls along. */
  function follow() {
    if (!held || !viewport) return
    const box = viewport.getBoundingClientRect()
    if (held.at < box.left + 40) viewport.scrollLeft -= 12
    else if (held.at > box.right - 40) viewport.scrollLeft += 12
    place()
    requestAnimationFrame(follow)
  }
  function letGo(cancel = false) {
    if (moving) {
      dropped = true
      const ids = columns.map((c) => c.id)
      const from = ids.indexOf(moving.id)
      if (!cancel && moving.to !== from) {
        ids.splice(moving.to, 0, ids.splice(from, 1)[0])
        onmove?.(ids)
      }
    }
    held = null
    moving = null
  }
</script>

<svelte:window onkeydown={(e) => moving && e.key === 'Escape' && (e.stopPropagation(), letGo(true))} />

{#snippet playButton(t: Track)}
  <button
    class={['playbtn', { playing: player.track?.id === t.id && player.playing }]}
    tabindex="-1"
    title="Preview"
    onclick={(e) => (e.stopPropagation(), play(t, { list: neighbours }))}
    ondblclick={(e) => e.stopPropagation()}><PlayIcon playing={player.track?.id === t.id && player.playing} size={16} /></button
  >
{/snippet}

<div class="box">
<div
  class={['viewport', { moving }]}
  style={shifts}
  bind:this={viewport}
  bind:clientHeight={height}
  bind:clientWidth={space}
  onscroll={(e) => (scrollTop = (e.target as HTMLElement).scrollTop)}
  tabindex="0"
  role="grid"
  aria-label="Songs"
  aria-multiselectable="true"
  aria-rowcount={total}
  onkeydown={keydown}
>
  <div class="head" style="width: {totalWidth}px" role="row">
    {#if PLAY_W}<div class="cell play" style="width: {PLAY_W}px" role="columnheader"><span class="sr-only">Play</span></div>{/if}
    {#each columns as c (c.id)}
      <div
        class={['cell th', { right: c.align === 'right', center: c.align === 'center', held: moving?.id === c.id, movable: onmove }]}
        style="width: {w(c)}px; translate: var(--m-{c.id})"
        title={onmove ? 'Drag to move' : undefined}
        onpointerdown={(e) => grab(e, c)}
        onpointermove={pull}
        onpointerup={() => letGo()}
        onpointercancel={() => letGo(true)}
        onclickcapture={(e) => dropped && (e.stopPropagation(), (dropped = false))}
        oncontextmenu={(e) => oncolumn && (e.preventDefault(), oncolumn({ x: e.clientX, y: e.clientY }, c))}
        role="columnheader"
        tabindex="-1"
        aria-sort={sort === c.sort || (c.kind === 'song' && sort === 'artist') ? (desc ? 'descending' : 'ascending') : 'none'}
      >
        {#if c.kind === 'song'}
          {#each [['title', 'Title'], ['artist', 'Artist']] as [by, name] (by)}
            <button class="sortbtn two" tabindex="-1" onclick={() => onsort(by)}>{name}{#if sort === by}<span class="arrow">{desc ? '▼' : '▲'}</span>{/if}</button>
          {/each}
        {:else if c.sort}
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
          ondblclick={() => onresize(c.id)}
          title="Drag to resize, double-click for the usual width"
        ></span>
      </div>
    {/each}
  </div>

  <div class="body" style="height: {total * ROW}px; width: {totalWidth}px">
    {#each rows as { i, t } (i)}
      <!-- Keyboard use is handled by the grid itself (arrows, Enter, Space). -->
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus -->
      <div
        class={['row', { now: t && player.track?.id === t.id, sel: t && selected.has(t.id), cursor: i === cursor, active: t && t.id === activeId, gone: t && t.status !== 'present' }]}
        style="transform: translateY({i * ROW}px)"
        role="row"
        aria-rowindex={i + 1}
        aria-selected={!!t && selected.has(t.id)}
        onclick={(e) => t && click(e, i, t)}
        ondblclick={() => t && play(t, { list: neighbours })}
        oncontextmenu={(e) => t && onmenu && (e.preventDefault(), openMenu({ x: e.clientX, y: e.clientY }, i, t))}
      >
        {#if t}
          {#if PLAY_W}<div class="cell play" style="width: {PLAY_W}px" role="gridcell">{@render playButton(t)}</div>{/if}
          {#each columns as c (c.id)}
            <div
              class={['cell', c.id, { right: c.align === 'right', center: c.align === 'center', held: moving?.id === c.id }]}
              style="width: {w(c)}px; translate: var(--m-{c.id})"
              role="gridcell"
              title={c.kind && c.kind !== 'place' ? undefined : (c.title ?? c.value)(t)}
            >
              {#if c.kind === 'art'}
                <span class="pic"><Artwork trackId={t.id} size={ROW - 10} seed={t.artist} radius="var(--radius-sm)" />{@render playButton(t)}</span>
              {:else if c.kind === 'song'}
                <span class="names"><b class="clip">{c.value(t)}{#if t.mix}{' '}<i>{t.mix}</i>{/if}</b><span class="clip">{t.artist ?? 'Unknown artist'}</span></span>
              {:else if c.kind === 'wave'}
                <MiniWave trackId={t.id} width={w(c) - 12} />
              {:else if c.kind === 'key'}
                <KeyChip code={t.key_camelot} size="sm" />
              {:else if c.kind === 'energy'}
                <EnergyMeter value={t.energy} />
              {:else if c.kind === 'place'}
                {#if c.value(t)}<span class="place"><i style:--at="{c.value(t)}%"></i><b>{c.value(t)}</b></span>{/if}
              {:else if c.kind === 'quality'}
                <QualityIcon verdict={t.quality_verdict} />
              {:else if c.kind === 'format'}
                <FormatBadge ext={t.ext} lossless={t.is_lossless} />
              {:else}
                <span class={["clip", { mine: c.mine?.(t) }]}>{c.value(t)}</span>
              {/if}
            </div>
          {/each}
          {#if onadd && onmenu}
            <div class="quick" role="gridcell">
              <button class="icon" tabindex="-1" title="Add to a playlist (P)" aria-label="Add {t.title ?? t.filename} to a playlist" onclick={(e) => (e.stopPropagation(), onadd(t))} ondblclick={(e) => e.stopPropagation()}><ListPlus size={17} /></button>
              <button class="icon" tabindex="-1" title="More" aria-label="More for {t.title ?? t.filename}" onclick={(e) => (e.stopPropagation(), openMenu({ x: e.clientX, y: e.clientY }, i, t))} ondblclick={(e) => e.stopPropagation()}><Ellipsis size={17} /></button>
            </div>
          {/if}
        {:else}
          <div class="cell ghost" role="gridcell" aria-label="Loading"><i></i></div>
        {/if}
      </div>
    {/each}
  </div>
</div>
  {#if error}
    <div class="wait"><Loading {error} onretry={() => ((error = null), loadPage(0))} /></div>
  {:else if version === 0}
    <div class="wait"><Loading rows={10} height="{ROW - 12}px" /></div>
  {:else if total === 0 && version > 0}
    <div class="msg">
      <p><strong>No songs match these filters.</strong></p>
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
  .th:focus {
    outline: none;
  }
  .movable {
    cursor: grab;
    touch-action: none;
  }
  .movable:hover {
    color: var(--text);
  }
  /* A measured value: how far along the library, and the number. */
  .place {
    display: flex;
    flex: 1;
    align-items: center;
    gap: var(--s-3);
    font-variant-numeric: tabular-nums;
  }
  .place b {
    min-width: 3ch;
    font-weight: inherit;
    text-align: right;
  }
  .place i {
    flex: 1;
    min-width: 0;
    height: 4px;
    border-radius: var(--r-full);
    background: linear-gradient(to right, var(--muted) var(--at), var(--surface-4) var(--at));
  }
  /* A column on its way: it lies on top, the others slide aside. */
  .moving {
    cursor: grabbing;
  }
  .moving .cell:not(.held) {
    transition: translate var(--fast) var(--ease);
  }
  .moving .held {
    position: relative;
    z-index: 1;
    align-self: stretch;
    background: var(--surface-3);
    color: var(--text);
  }
  .moving .th,
  .moving .sortbtn {
    cursor: grabbing;
  }
  .wait {
    position: absolute;
    inset: calc(var(--control) + var(--s-3)) 0 auto;
    padding: 0 var(--s-5);
  }
  .sortbtn {
    all: unset;
    align-self: stretch;
    display: inline-flex;
    align-items: center;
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
  .names {
    display: grid;
    min-width: 0;
    line-height: 1.35;
  }
  .names b {
    font-size: var(--t-3);
    font-weight: 600;
    color: var(--text);
  }
  .names i {
    font-style: normal;
    font-weight: 400;
    color: var(--muted);
  }
  :global([data-density='compact']) .names {
    display: flex;
    align-items: baseline;
    gap: var(--s-4);
  }
  :global([data-density='compact']) .names b {
    flex: 0 1 auto;
    font-size: var(--t-2);
  }
  .two + .two {
    margin-left: var(--s-5);
  }
  .pic {
    position: relative;
    display: flex;
  }
  .pic .playbtn {
    position: absolute;
    inset: 0;
    border-radius: var(--radius-sm);
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0.88;
  }
  .pic .playbtn:hover:not(:disabled) {
    background: var(--picture);
    color: var(--picture-text);
    opacity: 1;
  }
  .quick {
    position: sticky;
    right: 0;
    display: flex;
    align-items: center;
    height: 100%;
    margin-left: auto;
    padding: 0 var(--s-3);
    background: var(--surface-2);
    visibility: hidden;
  }
  .row:hover .quick {
    visibility: visible;
  }
  .sel .quick {
    background: var(--accent-row);
  }
  .row.now .title,
  .row.now .song b {
    color: var(--chart-hot);
  }
  .ghost i {
    width: 220px;
    height: 8px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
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
  .row.cursor .playbtn,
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
  .mine {
    color: var(--text);
    font-weight: 600;
  }
</style>
