<script lang="ts">
  // One playlist the user made (M22): play it, put it in order, take tracks out.
  // Ordering uses pointer events: the desktop window keeps the browser's own drag and drop
  // for files. With the keyboard: focus the grip, then arrow up / down.
  import { Download, GripVertical, ListMusic, Pencil, Trash2, Usb, WandSparkles, X } from '@lucide/svelte'
  import { api, download, errorText, type MatchedItem, type PlaylistDetail } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import * as f from '../lib/format'
  import { showKey } from '../lib/keys'
  import { fileFormat } from '../lib/match'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { tracks } from '../lib/playlists'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { exportToUsb } from '../lib/usb.svelte'
  import ClubCheck from './ClubCheck.svelte'
  import Artwork from './Artwork.svelte'
  import EmptyState from './EmptyState.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import Mosaic from './Mosaic.svelte'
  import Section from './Section.svelte'
  import SuggestOrder from './SuggestOrder.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import ChartCard from './charts/ChartCard.svelte'
  import SetFlow from './charts/SetFlow.svelte'

  let {
    detail,
    onchange,
    onreload,
    ondeleted,
  }: {
    detail: PlaylistDetail
    onchange: (d: PlaylistDetail) => void
    onreload: () => void
    ondeleted: () => void
  } = $props()

  const ROW = 44
  let list: HTMLOListElement | undefined = $state()
  let saving = $state(false)
  let suggesting = $state(false)
  let find = $state('')
  const fits = (it: MatchedItem) => `${it.artist ?? ''} ${it.title ?? ''} ${it.mix ?? ''}`.toLowerCase().includes(find.trim().toLowerCase())
  let from = $state<number | null>(null) // the row being dragged
  let to = $state(0) // it would land before this row

  const items = $derived(detail.items)
  const here = $derived(items.filter((it) => it.match.track))
  const minutes = $derived(here.reduce((s, it) => s + (it.match.track!.duration_s ?? 0), 0))
  const covers = $derived([...new Set(here.flatMap((it) => (it.match.track!.has_artwork ? [it.match.track!.id] : [])))].slice(0, 4))
  const flow = $derived(
    items.map((it) => {
      const t = it.match.track
      return {
        position: it.position,
        label: `${it.artist ?? '?'} – ${it.title ?? ''}`,
        trackId: t?.id ?? null,
        bpm: t?.bpm ?? null,
        key: t?.key_camelot ?? null,
        energy: t?.energy ?? null,
      }
    }),
  )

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
    to = Math.max(0, Math.min(items.length, Math.round((pointerY - list.getBoundingClientRect().top) / ROW)))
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

  async function remove(i: number) {
    const it = items[i]
    const id = it.match.track?.id
    if (!(await arrange(items.filter((_, k) => k !== i).map((x) => x.position)))) return
    const undo = async () => {
      try {
        await api.post(`/api/playlists/${detail.id}/tracks`, { track_ids: [id] })
        const now = await api.get<PlaylistDetail>(`/api/playlists/${detail.id}`)
        const order = now.items.map((x) => x.position)
        order.splice(i, 0, order.pop()!)
        await api.put(`/api/playlists/${detail.id}/tracks`, { positions: order, expected: order.length })
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
      }
      onreload()
    }
    toast(`“${it.title}” taken out of the playlist.`, id ? { action: { label: 'Undo', run: undo } } : {})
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
</script>

<header>
  {#if covers.length}<div class="cover"><Mosaic ids={covers} size={112} radius="8px" /></div>
  {:else}<div class="cover blank"><ListMusic size={40} /></div>{/if}
  <div class="head">
    <div class="muted small">Your playlist</div>
    <h1>{detail.name}</h1>
    <div class="muted">{tracks(items.length)}{minutes ? ` · ${f.duration(minutes)}` : ''}{#if items.length > here.length}{' '}· <span class="tone-warn">{items.length - here.length} not in your library any more</span>{/if}</div>
    <div class="actions">
      <button class="primary" disabled={!here.length} onclick={() => start(here[0])}><PlayIcon playing={false} size={13} /> Play</button>
      <button disabled={!here.length} onclick={() => exportToUsb([detail.id])}><Usb size={15} /> Export to USB…</button>
      <button disabled={!here.length} onclick={exportM3u8} title="An M3U8 playlist file with your files in this order"><Download size={15} /> Export for Rekordbox</button>
      <button disabled={here.length < 3 || here.length > 1000} onclick={() => (suggesting = true)}><WandSparkles size={14} /> Suggest an order…</button>
      <button onclick={rename}><Pencil size={14} /> Rename…</button>
      <button class="icon" onclick={destroy} title="Delete the playlist" aria-label="Delete the playlist"><Trash2 size={15} /></button>
    </div>
  </div>
</header>
{#if suggesting}<SuggestOrder {detail} onuse={(p) => ((suggesting = false), reorder(p))} onclose={() => (suggesting = false)} />{/if}

{#if here.length}{#key detail.id}<div class="check"><ClubCheck playlists={[detail.id]} /></div>{/key}{/if}

{#if !items.length}
  <EmptyState icon={ListMusic} title="Nothing in it yet" text="Select tracks in the Library, right-click and choose “Add to playlist…”, or press P.">
    <a class="button primary" href={href('library')}>Go to the library</a>
  </EmptyState>
{:else}
  {#if flow.some((p) => p.bpm !== null)}
    <Section id="playlist.flow" title="Set flow">
      <ChartCard
        title="Tempo, key and energy"
        subtitle="In this order. It follows when you move a track."
        head={['#', 'Track', 'BPM', 'Key', 'Energy']}
        rows={flow.map((p) => [
          p.position + 1,
          p.label,
          p.bpm !== null ? Math.round(p.bpm) : '–',
          p.key ? showKey(p.key) : '–',
          p.energy !== null ? (p.energy * 10).toFixed(1) : '–',
        ])}
      >
        <SetFlow points={flow} onpick={(p) => start(items[p.position])} />
      </ChartCard>
    </Section>
  {/if}

  {#if items.length > 25}
    <div class="find">
      <input type="search" placeholder="Find a track…" aria-label="Find a track in this playlist" bind:value={find} />
      {#if find.trim()}<span class="muted">{tracks(items.filter(fits).length)} found. Clear the search to move tracks.</span>{/if}
    </div>
  {/if}
  <ol bind:this={list} class={{ dragging: from !== null }}>
    {#each items as it, i (it.position)}
      {@const t = it.match.track}
      {#if fits(it)}
      <li class={{ gone: !t, held: from === i, before: from !== null && to === i, after: from !== null && to === items.length && i === items.length - 1 }}>
        <button
          class="grip"
          aria-label="Move {it.title}: arrow up or down"
          title="Drag to move (or arrow keys)"
          disabled={!!find.trim()}
          onpointerdown={(e) => grab(e, i)}
          onpointermove={(e) => (pointerY = e.clientY)}
          onpointerup={drop}
          onpointercancel={() => (from = null)}
          onkeydown={(e) => gripKey(e, i)}><GripVertical size={15} /></button
        >
        <span class="pos num">{i + 1}</span>
        {#if t}
          <button class={['icon', 'play', { on: isPlaying(t.id) }]} title="Play" aria-label="Play {it.title}" onclick={() => start(it)}><PlayIcon playing={isPlaying(t.id)} size={13} /></button>
          <Artwork trackId={t.has_artwork ? t.id : null} seed={it.artist} size={32} />
        {:else}<span></span><span></span>{/if}
        <div class="what">
          <div class="title">
            {#if t}<a href={href('library', { track: t.id })}>{it.title}</a>{:else}{it.title}{/if}
            {#if it.mix}<span class="muted">{it.mix}</span>{/if}
          </div>
          <div class="muted small">{it.artist ?? ''}{#if !t}{' '}· <span class="tone-warn">not in your library any more</span>{/if}</div>
        </div>
        <span class="num">{t?.bpm ? f.bpm(t.bpm) : ''}</span>
        <span>{#if t?.key_camelot}<KeyChip code={t.key_camelot} />{/if}</span>
        <span>{#if t?.energy != null}<EnergyMeter value={t.energy} />{/if}</span>
        <span class="muted small">{t ? fileFormat(t) : ''}</span>
        <span class="num muted">{f.duration(it.duration_s)}</span>
        <button class="icon out" title="Take out of the playlist" aria-label="Take {it.title} out of the playlist" onclick={() => remove(i)}><X size={14} /></button>
      </li>
      {/if}
    {/each}
  </ol>
{/if}

<style>
  .check {
    margin: var(--s-5) 0;
  }
  header {
    display: flex;
    gap: var(--s-6);
    align-items: flex-end;
    margin-bottom: var(--s-6);
  }
  .cover {
    flex: none;
    width: 112px;
    height: 112px;
    overflow: hidden;
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
  }
  .blank {
    display: grid;
    place-items: center;
    color: var(--muted);
    background: var(--surface-4);
  }
  .head {
    min-width: 0;
  }
  h1 {
    margin: 0;
    font-size: var(--t-5);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    margin-top: var(--s-5);
  }
  .actions button {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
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
    grid-template-columns: 28px 28px 28px 32px minmax(0, 1fr) 48px 44px 64px 80px 48px 28px;
    gap: var(--s-4);
    align-items: center;
    height: 44px;
    /* Rows far outside the window cost nothing. */
    content-visibility: auto;
    contain-intrinsic-height: 44px;
    border-bottom: 1px solid var(--border);
  }
  li:hover {
    background: var(--surface-2);
  }
  .find {
    position: sticky;
    top: calc(-1 * var(--s-7));
    z-index: 5;
    display: flex;
    align-items: center;
    gap: var(--s-4);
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
  .play.on {
    color: var(--accent);
  }
  .what > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .title {
    font-weight: 500;
  }
  .title a {
    color: inherit;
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
