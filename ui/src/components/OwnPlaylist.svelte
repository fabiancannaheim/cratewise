<script lang="ts">
  // One playlist the user made (M22): play it, put it in order, take tracks out.
  // Ordering uses pointer events: the desktop window keeps the browser's own drag and drop
  // for files. With the keyboard: focus the grip, then arrow up / down.
  import { MapPin, Download, Ellipsis, Headphones, GripVertical, ListMusic, Pencil, ShieldCheck, Trash2, TriangleAlert, Usb, WandSparkles, X, Plane } from '@lucide/svelte'
  import HasCues from './cues/HasCues.svelte'
  import { openCues } from '../lib/cues.svelte'
  import { api, download, errorText, type MatchedItem, type PlaylistDetail } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import * as f from '../lib/format'
  import { clubMarks } from '../lib/clubmarks.svelte'
  import { finds, songText } from '../lib/find'
  import { fileFormat } from '../lib/match'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { tracks } from '../lib/playlists'
  import { href, navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { ROW, ui } from '../lib/ui.svelte'
  import { exportToUsb } from '../lib/usb.svelte'
  import ClubCheck from './ClubCheck.svelte'
  import ClubMark from './ClubMark.svelte'
  import EmptyState from './EmptyState.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import Menu, { below, type MenuItem } from './Menu.svelte'
  import PlayCover from './PlayCover.svelte'
  import PlaylistHead from './PlaylistHead.svelte'
  import Transitions from './Transitions.svelte'
  import SuggestOrder from './SuggestOrder.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import FlowSection from './charts/FlowSection.svelte'
  import { flowOf } from './charts/SetFlow.svelte'

  let {
    detail,
    shown,
    onshow,
    onchange,
    onreload,
    ondeleted,
  }: {
    detail: PlaylistDetail
    /** The song in the panel beside the list. */
    shown: number | null
    onshow: (id: number) => void
    onchange: (d: PlaylistDetail) => void
    onreload: () => void
    ondeleted: () => void
  } = $props()

  const row = $derived(ROW[ui.density])
  const thumb = $derived(row - 12)
  let list: HTMLOListElement | undefined = $state()
  let saving = $state(false)
  let suggesting = $state(false)
  let hearing = $state(false)
  let checking = $state(false)
  let find = $state('')
  let faulty = $state(false) // only songs the club check found something in
  const club = clubMarks(() => (detail.items.length ? detail.id : null))
  const mark = (it: MatchedItem) => (it.match.track ? club.found.get(it.match.track.id) : undefined)
  const fits = (it: MatchedItem) => (!faulty || !!mark(it)) && finds(songText(it), find)
  let from = $state<number | null>(null) // the row being dragged
  let to = $state(0) // it would land before this row

  const items = $derived(detail.items)
  const marked = $derived(items.filter(mark))
  const broken = $derived(marked.filter((it) => mark(it)!.level === 'problem'))
  const partly = $derived(faulty || !!find.trim())
  $effect(() => {
    if (!marked.length) faulty = false
  })
  const here = $derived(items.filter((it) => it.match.track))
  const minutes = $derived(here.reduce((s, it) => s + (it.match.track!.duration_s ?? 0), 0))
  const covers = $derived([...new Set(here.flatMap((it) => (it.match.track!.has_artwork ? [it.match.track!.id] : [])))].slice(0, 4))
  const flow = $derived(flowOf(items))

  const playing = (it: MatchedItem): Playing => it.match.track as Playing
  function start(it: MatchedItem | undefined) {
    if (it?.match.track) play(playing(it), { list: fromList(here.map(playing)) })
  }
  const isPlaying = (id: number) => player.track?.id === id && player.playing

  async function arrange(positions: number[]): Promise<boolean> {
    if (saving) return false
    saving = true
    try {
      onchange(await api.put<PlaylistDetail>(`/api/playlists/${detail.id}/tracks`, { positions, expected: items.length }))
      return true
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      onreload()
      return false
    } finally {
      saving = false
    }
  }

  /** Move row `a` so that it lands before row `b` (b = length: to the end). */
  function move(a: number, b: number) {
    if (b === a || b === a + 1) return Promise.resolve(false)
    const order = items.map((it) => it.position)
    const [x] = order.splice(a, 1)
    order.splice(b > a ? b - 1 : b, 0, x)
    return arrange(order)
  }

  /** Take over a suggested order. Undo puts back the one before. */
  async function reorder(positions: number[]) {
    const back = positions.map((_, i) => positions.indexOf(i))
    const id = detail.id
    const order = (d: PlaylistDetail) => JSON.stringify(d.items.map((it) => [it.match.track?.id, it.artist, it.title]))
    if (!(await arrange(positions))) return
    const saved = order(detail)
    const undo = async () => {
      try {
        // By then the page may show another playlist, or this one was changed again.
        const now = await api.get<PlaylistDetail>(`/api/playlists/${id}`)
        if (order(now) !== saved) return toast('The playlist changed in the meantime, so its order stays as it is now.')
        await api.put(`/api/playlists/${id}/tracks`, { positions: back, expected: back.length })
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
      }
      onreload()
    }
    toast('New order saved.', { timeout: 12000, action: { label: 'Undo', run: undo } })
  }

  function grab(e: PointerEvent, i: number) {
    if (e.button !== 0 || saving) return
    from = i
    to = i
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    pointerY = e.clientY
    requestAnimationFrame(follow)
  }
  let pointerY = 0
  /** While dragging: where it would land, and scrolling near the edges of the page. */
  function follow() {
    if (from === null || !list) return
    const page = list.closest<HTMLElement>('.page')
    if (page) {
      const box = page.getBoundingClientRect()
      if (pointerY < box.top + 48) page.scrollTop -= 10
      else if (pointerY > box.bottom - 48) page.scrollTop += 10
    }
    to = Math.max(0, Math.min(items.length, Math.round((pointerY - list.getBoundingClientRect().top) / row)))
    requestAnimationFrame(follow)
  }
  function drop() {
    if (from === null) return
    const a = from
    from = null
    move(a, to)
  }

  async function gripKey(e: KeyboardEvent, i: number) {
    const b = e.key === 'ArrowUp' ? i - 1 : e.key === 'ArrowDown' ? i + 2 : null
    if (b === null || b < 0 || b > items.length) return
    e.preventDefault()
    e.stopPropagation()
    const target = e.key === 'ArrowUp' ? i - 1 : i + 1
    if (await move(i, b)) requestAnimationFrame(() => list?.querySelectorAll<HTMLElement>('.grip')[target]?.focus())
  }

  async function remove(gone: MatchedItem[]) {
    const list = detail.id
    const places = gone.map((it) => items.indexOf(it)).toSorted((a, b) => a - b)
    const ids = places.map((i) => items[i].match.track?.id)
    const text = gone.length === 1 ? `“${gone[0].title}” taken out of the playlist.` : `${tracks(gone.length)} taken out of the playlist.`
    if (!(await arrange(items.filter((it) => !gone.includes(it)).map((x) => x.position)))) return
    const undo = async () => {
      try {
        // They come back at the end, then each goes to its old place.
        await api.post(`/api/playlists/${list}/tracks`, { track_ids: ids })
        const now = await api.get<PlaylistDetail>(`/api/playlists/${list}`)
        const order = now.items.map((x) => x.position)
        const back = order.splice(order.length - ids.length)
        places.forEach((i, n) => order.splice(i, 0, back[n]))
        await api.put(`/api/playlists/${list}/tracks`, { positions: order, expected: order.length })
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
      }
      onreload()
    }
    toast(text, ids.every((id) => id) ? { timeout: 12000, action: { label: 'Undo', run: undo } } : {})
  }

  async function rename() {
    const name = await ask({ title: 'Rename the playlist', action: 'Rename', input: { label: 'Name', value: detail.name } })
    if (!name) return
    try {
      await api.patch(`/api/playlists/${detail.id}`, { name })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    onreload()
  }

  async function destroy() {
    if (!(await ask({ title: `Delete “${detail.name}”?`, text: 'Only the list is deleted. Your music files stay where they are.', action: 'Delete playlist', danger: true }))) return
    try {
      await api.del(`/api/playlists/${detail.id}`)
      ondeleted()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function exportM3u8() {
    try {
      await download(`/api/playlists/${detail.id}/export.m3u8`)
      toast('Saved to your Downloads folder. In Rekordbox: File → Import → Import Playlist.', { timeout: 12000 })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  let menu = $state<{ x: number; y: number } | null>(null)
  const more = $derived<MenuItem[]>([
    { label: 'Hear the transitions…', icon: Headphones, onclick: () => (hearing = true), disabled: here.length < 2 },
    { label: 'See it as a flight', icon: Plane, onclick: () => navigate('flight', { playlist: String(detail.id) }), disabled: here.length < 2 },
    { label: 'Build a set from it…', icon: WandSparkles, onclick: () => navigate('set', { playlist: String(detail.id) }), disabled: here.length < 3 },
    { label: 'Export for Rekordbox', icon: Download, onclick: exportM3u8, disabled: !here.length },
    { label: 'Set cues in these songs', icon: MapPin, onclick: () => openCues(here[0].match.track!.id, here.map((it) => it.match.track!.id)), disabled: !here.length },
    { label: 'Rename…', icon: Pencil, onclick: rename },
    'separator',
    { label: 'Delete the playlist', icon: Trash2, onclick: destroy, danger: true },
  ])
</script>

<PlaylistHead {detail} {covers}>
  {#snippet facts()}
    {tracks(items.length)}{minutes ? `, ${f.duration(minutes)}` : ''}{#if items.length > here.length}, <span class="tone-warn">{items.length - here.length} not in your library any more</span>{/if}
  {/snippet}
  {#snippet actions()}
    <button class="primary big" disabled={!here.length} onclick={() => start(here[0])}><PlayIcon playing={false} size={16} /> Play</button>
    <button class="big" disabled={!here.length} onclick={() => exportToUsb([detail.id])}><Usb size={17} /> Export to USB…</button>
    <button class="big" disabled={here.length < 3 || here.length > 1000} onclick={() => (suggesting = true)}><WandSparkles size={16} /> Suggest an order…</button>
    <button class="big" disabled={checking || !here.length} onclick={() => (checking = true)} title="Looks for cut-off files, dropouts, weak sound and bass that disappears in mono"><ShieldCheck size={17} /> Check for the club</button>
    <button class="big icon" aria-haspopup="menu" title="More" aria-label="More for this playlist" onclick={(e) => (menu = below(e))}><Ellipsis size={18} /></button>
  {/snippet}
</PlaylistHead>
{#if menu}<Menu {...menu} items={more} onclose={() => (menu = null)} />{/if}
{#if hearing}<Transitions songs={here.flatMap((it) => it.match.track ?? [])} onclose={() => (hearing = false)} />{/if}
{#if suggesting}<SuggestOrder {detail} onuse={(p) => ((suggesting = false), reorder(p))} onclose={() => (suggesting = false)} />{/if}

{#if !items.length}
  <EmptyState icon={ListMusic} title="Nothing in it yet" text="Select songs in the Library, right-click and choose “Add to playlist…”, or press P.">
    <a class="button primary" href={href('library')}>Go to the library</a>
  </EmptyState>
{:else}
  {#if checking}<div class="check"><ClubCheck playlists={[detail.id]} open /></div>{/if}
  <FlowSection points={flow} onpick={(p) => start(items[p.position])} />

  <div class="find">
    <input type="search" placeholder="Find a song…" aria-label="Find a song in this playlist" bind:value={find} />
    {#if marked.length}
      <button class={{ on: faulty }} aria-pressed={faulty} title="The club check found something in these" onclick={() => (faulty = !faulty)}><TriangleAlert size={15} class="tone-warn" /> May sound wrong <span class="num">{marked.length}</span></button>
    {/if}
    {#if faulty}
      {#if broken.length && broken.length < marked.length}<button disabled={saving} onclick={() => remove(broken)}>Take out the {broken.length} with a problem</button>{/if}
      <button disabled={saving} onclick={() => remove(marked)}>Take out {marked.length === 1 ? 'this song' : `all ${marked.length}`}</button>
    {/if}
    {#if find.trim()}<span class="muted" role="status">{tracks(items.filter(fits).length)} found.</span>{/if}
    {#if partly}<span class="muted">To move songs, show them all.</span>{/if}
  </div>
  <div class="fit">
  <ol bind:this={list} style:--thumb="{thumb}px" class={{ dragging: from !== null }}>
    {#each items as it, i (it.position)}
      {@const t = it.match.track}
      {#if fits(it)}
      <li class={{ gone: !t, held: from === i, sounds: !!t && player.track?.id === t.id, shown: !!t && shown === t.id, before: from !== null && to === i, after: from !== null && to === items.length && i === items.length - 1 }}>
        <button
          class="grip"
          aria-label="Move {it.title}: arrow up or down"
          title="Drag to move (or arrow keys)"
          disabled={partly}
          onpointerdown={(e) => grab(e, i)}
          onpointermove={(e) => (pointerY = e.clientY)}
          onpointerup={drop}
          onpointercancel={() => (from = null)}
          onkeydown={(e) => gripKey(e, i)}><GripVertical size={15} /></button
        >
        <span class="pos num">{i + 1}</span>
        {#if t}
          <PlayCover trackId={t.has_artwork ? t.id : null} seed={it.artist} size={thumb} name={it.title ?? ''} on={isPlaying(t.id)} onclick={() => start(it)} />
        {:else}<span></span>{/if}
        <div class="what">
          <div class="title">
            {#if t}<a href={href('playlists', { id: detail.id, track: t.id })} aria-current={shown === t.id || undefined} onclick={(e) => { if (!e.ctrlKey && !e.shiftKey) { e.preventDefault(); onshow(t.id) } }}>{it.title}</a>{:else}{it.title}{/if}
            {#if it.mix}<span class="muted">{it.mix}</span>{/if}
            <HasCues id={t?.id} />
            {#if !faulty}<ClubMark found={mark(it)} />{/if}
          </div>
          <div class="muted artist">{it.artist ?? ''}{#if !t}{' '}· <span class="tone-warn">not in your library any more</span>{/if}{#if faulty}{' '}· <ClubMark long found={mark(it)} />{/if}</div>
        </div>
        <span class="num">{t?.bpm ? f.bpm(t.bpm) : ''}</span>
        <span>{#if t?.key_camelot}<KeyChip code={t.key_camelot} />{/if}</span>
        <span class="energy">{#if t?.energy != null}<EnergyMeter value={t.energy} />{/if}</span>
        <span class="muted small fmt">{t ? fileFormat(t) : ''}</span>
        <span class="num muted">{f.duration(it.duration_s)}</span>
        <button class="icon out" title="Take out of the playlist" aria-label="Take {it.title} out of the playlist" onclick={() => remove([it])}><X size={14} /></button>
      </li>
      {/if}
    {/each}
  </ol>
  </div>
{/if}

<style>
  .check {
    margin: var(--s-5) 0;
  }
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .dragging {
    cursor: grabbing;
    user-select: none;
  }
  li {
    position: relative;
    display: grid;
    grid-template-columns: 28px 28px var(--thumb) minmax(0, 1fr) 56px 48px 48px 88px 52px var(--control);
    gap: var(--s-4);
    align-items: center;
    height: var(--row);
    /* Rows far outside the window cost nothing. */
    content-visibility: auto;
    contain-intrinsic-height: var(--row);
    border-bottom: 1px solid var(--border);
  }
  li:hover {
    background: var(--surface-2);
  }
  li.shown {
    background: var(--accent-row);
  }
  /* A click anywhere on the row shows the song: the title's link is stretched over it. What can
     be pressed lies above that. */
  .title a::after {
    content: '';
    position: absolute;
    inset: 0;
  }
  .title a:focus-visible {
    outline: none;
  }
  .title a:focus-visible::after {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  li > :global(button) {
    position: relative;
    z-index: 1;
  }
  .fit {
    container-type: inline-size;
  }
  @container (max-width: 760px) {
    li {
      grid-template-columns: 28px 28px var(--thumb) minmax(0, 1fr) 56px 48px 52px var(--control);
    }
    .energy,
    .fmt {
      display: none;
    }
  }
  .find {
    position: sticky;
    top: calc(-1 * var(--s-7));
    z-index: 5;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3) var(--s-4);
    padding: var(--s-4) 0;
    background: var(--bg);
  }
  .find input {
    width: 260px;
  }
  .held {
    background: var(--accent-row);
  }
  .before::before,
  .after::after {
    content: '';
    position: absolute;
    left: 0;
    right: 0;
    top: -1px;
    height: 2px;
    background: var(--accent);
  }
  .after::after {
    top: auto;
    bottom: -1px;
  }
  .grip {
    display: grid;
    place-items: center;
    height: 100%;
    padding: 0;
    border: 0;
    background: none;
    color: var(--faint);
    cursor: grab;
    touch-action: none;
  }
  .dragging .grip {
    cursor: grabbing;
  }
  .pos {
    text-align: right;
    color: var(--faint);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .sounds .title a {
    color: var(--accent);
  }
  .artist {
    font-size: var(--t-2);
  }
  :global([data-density='compact']) .what {
    display: flex;
    gap: var(--s-4);
    align-items: baseline;
  }
  .what > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .title {
    font-weight: 600;
  }
  .title a {
    color: inherit;
    text-decoration: none;
  }
  .title a:hover {
    text-decoration: underline;
  }
  .gone .title {
    color: var(--muted);
  }
  .out {
    opacity: 0;
  }
  li:hover .out,
  .out:focus-visible {
    opacity: 1;
  }
</style>
