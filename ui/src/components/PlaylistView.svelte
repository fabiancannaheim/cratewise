<script lang="ts">
  // One playlist. Your own: OwnPlaylist. Imported: matched against the library (M9, docs/PLAN_V2.md).
  // One row per song. What your file is gets said only where it differs or something is to do.
  import Loading from './Loading.svelte'
  import { MapPin, ArrowLeft, Check, CircleHelp, ClipboardList, Download, Ellipsis, FileSpreadsheet, ListPlus, RefreshCw, ShieldCheck, TriangleAlert, Usb, WandSparkles, Plane } from '@lucide/svelte'
  import HasCues from './cues/HasCues.svelte'
  import { openCues } from '../lib/cues.svelte'
  import { onMount, tick } from 'svelte'
  import { toast } from '../lib/toast.svelte'
  import { jobState, whenJobDone } from '../lib/jobs.svelte'
  import {
    api,
    download,
    errorText,
    type MissingRow,
    type MatchedFile,
    type MatchedItem,
    type MatchStatus,
    type PlaylistDetail,
    type Track,
    type TrackPage,
  } from '../lib/api'
  import * as f from '../lib/format'
  import { clubMarks } from '../lib/clubmarks.svelte'
  import { finds, songText } from '../lib/find'
  import ClubMark from './ClubMark.svelte'
  import { fileFormat, ORDER, ownedShare, STATUS } from '../lib/match'
  import { play, player, type Neighbours, type Playing } from '../lib/player.svelte'
  import ClubCheck from './ClubCheck.svelte'
  import OwnPlaylist from './OwnPlaylist.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import Coverage from './Coverage.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import Menu, { below, type MenuItem } from './Menu.svelte'
  import PlayCover from './PlayCover.svelte'
  import PlaylistHead from './PlaylistHead.svelte'
  import FlowSection from './charts/FlowSection.svelte'
  import { flowOf, type FlowPoint } from './charts/SetFlow.svelte'
  import { ROW, ui } from '../lib/ui.svelte'
  import { paneWidth } from '../lib/panes.svelte'
  import { href, navigate, replaceParams, route } from '../lib/router.svelte'
  import PlaylistSong from './PlaylistSong.svelte'
  import Splitter from './Splitter.svelte'
  import { exportToUsb } from '../lib/usb.svelte'
  import { EDITED } from '../lib/values'
  import { ask } from '../lib/ask.svelte'
  import { createPlaylist, tracks } from '../lib/playlists'

  let { id, onback }: { id: number; onback: () => void } = $props()

  let detail = $state<PlaylistDetail | null>(null)
  let error = $state<string | null>(null)
  let show = $state<MatchStatus | 'all' | 'club'>('all')
  let query = $state('')
  let busy = $state<number | null>(null) // position being saved
  let picking = $state<number | null>(null) // position with the library search open
  let pickQuery = $state('')
  let pickResults = $state<Track[]>([])

  $effect(() => {
    void id
    checking = false
    detail = null
    shop = new Map()
    picking = null
    load(id)
  })

  let shop = $state<Map<number, MissingRow>>(new Map())
  let checking = $state(false)
  const thumb = $derived(ROW[ui.density] - 12)
  let exporting = $state(false)

  async function load(pid: number) {
    error = null
    try {
      const got = await api.get<PlaylistDetail>(`/api/playlists/${pid}`)
      if (pid !== id) return // another one was opened meanwhile
      detail = got
      if (got.source === 'own') return
      const m = await api.get<{ items: MissingRow[] }>(`/api/playlists/${pid}/missing`)
      if (pid === id) shop = new Map(m.items.map((r) => [r.position, r]))
    } catch (e) {
      if (pid === id) error = errorText(e)
    }
  }

  // ---- M10: export for Rekordbox, shopping list, refresh

  const mine = $derived(detail ? detail.counts.owned + detail.counts.owned_edit : 0)

  async function exportM3u8(withUncertain = false) {
    if (!detail) return
    exporting = true
    try {
      const h = await download(`/api/playlists/${detail.id}/export.m3u8`, { uncertain: withUncertain })
      const n = Number(h.get('X-Cratewise-Tracks') ?? 0)
      const skipped = Number(h.get('X-Cratewise-Skipped') ?? 0)
      toast(
        `Saved ${tracks(n)} to your Downloads folder. In Rekordbox: File → Import → Import Playlist.` +
          (skipped ? ` ${skipped} file${skipped === 1 ? ' was' : 's were'} not found (moved?): scan again.` : ''),
        { tone: skipped ? 'error' : 'ok', timeout: 12000 },
      )
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      exporting = false
    }
  }

  async function copyShopping(withUncertain = false) {
    if (!detail) return
    try {
      const m = await api.get<{ text: string; items: MissingRow[] }>(`/api/playlists/${detail.id}/missing`, {
        uncertain: withUncertain,
      })
      await navigator.clipboard.writeText(m.text)
      toast(`Copied ${tracks(m.items.length)} to buy.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function downloadCsv(withUncertain = false) {
    if (!detail) return
    try {
      await download(`/api/playlists/${detail.id}/missing.csv`, { uncertain: withUncertain })
      toast('Saved the shopping list (CSV) to your Downloads folder.')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  /** An own playlist with the songs of this one that are in the library. */
  async function makeOwn() {
    if (!detail) return
    const n = mine
    const name = await ask({
      title: 'Make your own playlist',
      text: `It starts with the ${n} song${n === 1 ? '' : 's'} you own. You can add, remove and reorder songs there; this one stays as it is.`,
      action: 'Create',
      input: { label: 'Name', value: detail.name },
    })
    if (name) await createPlaylist(name, { from_playlist: detail.id }, true)
  }

  let refreshJob = $state<number | null>(null)
  const refreshing = $derived(
    refreshJob !== null && jobState.jobs.some((j) => j.id === refreshJob && ['queued', 'running'].includes(j.status)),
  )

  async function refresh() {
    if (!detail || !detail.source_id) return
    const liked = detail.source === 'spotify_liked'
    try {
      const job = await api.post<{ id: number }>('/api/jobs', {
        kind: 'spotify_import',
        params: { playlists: liked ? [] : [detail.source_id], liked, only_changed: true },
      })
      refreshJob = job.id
      stopWaiting = whenJobDone(job.id, () => {
        refreshJob = null
        if (detail) load(detail.id)
      })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  // The less common things sit in a menu; with songs still to check there is a second way.
  let menu = $state<{ x: number; y: number } | null>(null)
  const more = $derived.by<MenuItem[]>(() => {
    if (!detail) return []
    const { missing, uncertain } = detail.counts
    const list: MenuItem[] = [{ label: 'See it as a flight', icon: Plane, onclick: () => navigate('flight', { playlist: String(id) }), disabled: playable.length < 2 }, { label: 'Build a set from it…', icon: WandSparkles, onclick: () => navigate('set', { playlist: String(id) }), disabled: mine < 3 }, { label: `Export for Rekordbox (${mine})`, icon: Download, onclick: () => exportM3u8(), disabled: exporting || !mine }]
    if (uncertain) list.push({ label: `…with the ${uncertain} to check (${mine + uncertain})`, onclick: () => exportM3u8(true), disabled: exporting })
    list.push({ label: 'Set cues in these songs', icon: MapPin, onclick: () => openCues(playable[0].id, playable.map((t) => t.id)), disabled: !playable.length })
    list.push('separator', { label: 'Copy the shopping list', icon: ClipboardList, onclick: () => copyShopping(), disabled: !missing })
    list.push({ label: 'Shopping list as a file (CSV)', icon: FileSpreadsheet, onclick: () => downloadCsv(), disabled: !missing })
    if (uncertain) {
      list.push({ label: `Copy it with the ${uncertain} to check`, onclick: () => copyShopping(true) })
      list.push({ label: `File with the ${uncertain} to check`, onclick: () => downloadCsv(true) })
    }
    if (detail.source !== 'csv') list.push('separator', { label: refreshing ? 'Looking for changes…' : 'Get changes from Spotify', icon: RefreshCw, onclick: refresh, disabled: refreshing })
    return list
  })

  /** What differs in your file: the mix, else the title or the artist. */
  function differs(it: MatchedItem): string {
    const t = it.match.track
    if (!t) return ''
    const same = (a: string | null | undefined, b: string | null | undefined) => (a ?? '').toLowerCase().trim() === (b ?? '').toLowerCase().trim()
    const plain = (m: string | null | undefined) => (same(m, 'Original Mix') || same(m, 'Original') ? '' : m)
    const out: string[] = []
    if (it.match.status === 'uncertain' || !same(t.title, it.title)) out.push(`${t.artist} – ${t.title}${t.mix ? ` (${t.mix})` : ''}`)
    else if (!same(plain(t.mix), plain(it.mix))) out.push(t.mix ?? 'Original Mix')
    const d = lengthDiff(it)
    if (d) out.push(`${d.slice(1)} ${d[0] === '+' ? 'longer' : 'shorter'}`)
    return out.join(', ')
  }

  let stopWaiting = () => {}
  onMount(() => {
    const edited = () => void load(id)
    window.addEventListener(EDITED, edited)
    return () => {
      window.removeEventListener(EDITED, edited)
      stopWaiting()
    }
  })

  // Songs the club check found something in. Your own playlists ask for themselves.
  const club = clubMarks(() => (detail && detail.source !== 'own' ? detail.id : null))
  const mark = (it: MatchedItem) => (it.match.track && it.match.status !== 'missing' ? club.found.get(it.match.track.id) : undefined)
  const marked = $derived(detail?.items.filter(mark).length ?? 0)
  $effect(() => {
    if (show === 'club' && !marked) show = 'all'
  })

  const items = $derived.by(() => {
    if (!detail) return []
    return detail.items.filter(
      (it) =>
        (show === 'all' || (show === 'club' ? !!mark(it) : it.match.status === show)) && finds(songText(it), query),
    )
  })

  const total = $derived(detail ? detail.items.length : 0)

  // Set flow: every song in playlist order, with your file's BPM / key / energy.
  const flow = $derived(flowOf(detail?.items ?? []))
  const covers = $derived(
    [...new Set((detail?.items ?? []).flatMap((it) => (it.match.status !== 'missing' && it.match.track?.has_artwork ? [it.match.track.id] : [])))].slice(0, 4),
  )
  function playPoint(p: FlowPoint) {
    const it = detail?.items[p.position]
    if (it?.match.track && it.match.status !== 'missing') playFile(it.match.track)
  }

  async function decide(it: MatchedItem, trackId: number, verdict: 'same' | 'not' | 'clear') {
    if (!detail) return
    busy = it.position
    // Show the answer right away; the reload below brings the server's view (U7).
    if (verdict === 'same' && it.match.track?.id === trackId) {
      detail.counts[it.match.status]--
      detail.counts.owned++
      it.match = { ...it.match, status: 'owned', source: 'user' }
    }
    try {
      await api.post(`/api/playlists/${detail.id}/items/${it.position}/decision`, { track_id: trackId, verdict })
      // A decision is about the song, so the same song elsewhere in the list changes too.
      await load(detail.id)
      picking = null
    } catch (e) {
      error = errorText(e)
      await load(detail.id) // undo the optimistic change
    } finally {
      busy = null
    }
  }

  function openPick(it: MatchedItem) {
    picking = picking === it.position ? null : it.position
    pickQuery = `${it.artist?.split(',')[0] ?? ''} ${it.title ?? ''}`.trim()
    pickResults = []
    if (picking !== null) search()
  }

  let searchTimer: ReturnType<typeof setTimeout> | undefined
  function search() {
    clearTimeout(searchTimer)
    searchTimer = setTimeout(async () => {
      const q = pickQuery.trim()
      if (!q) return (pickResults = [])
      try {
        const found = (await api.get<TrackPage>('/api/tracks', { q, limit: 8 })).items
        if (q === pickQuery.trim()) pickResults = found
      } catch (e) {
        error = errorText(e)
      }
    }, 200)
  }

  const asPlaying = (f: MatchedFile): Playing => ({
    id: f.id, artist: f.artist, title: f.title, mix: f.mix, duration_s: f.duration_s,
  }) // prettier-ignore

  /** Previous / next: your files in playlist order. */
  const neighbours: Neighbours = (id, step) => {
    const files = items.flatMap((it) => (it.match.track ? [it.match.track] : []))
    const k = files.findIndex((f) => f.id === id)
    return k < 0 || !files[k + step] ? undefined : asPlaying(files[k + step])
  }

  function playFile(file: MatchedFile) {
    play(asPlaying(file), { list: neighbours })
  }

  const playable = $derived((detail?.items ?? []).flatMap((it) => (it.match.track && it.match.status !== 'missing' ? [it.match.track] : [])))

  // ---- the song beside the list. It is in the address, so it is still there after setting cues.
  const shown = $derived(Number(route.params.get('track')) || null)
  let page = $state<HTMLElement>()
  function showSong(song: number | null) {
    const p = new URLSearchParams(route.params)
    if (song) p.set('track', String(song))
    else p.delete('track')
    replaceParams(p)
  }
  function closeSong() {
    left = shown
    showSong(null)
  }
  // Closed: the focus goes back to the song, once the list is there, unless it is somewhere else by then.
  let left = $state<number | null>(null)
  $effect(() => {
    if (!left || !detail) return
    const song = left
    left = null
    void tick().then(() => {
      const now = document.activeElement
      if (!now || now === document.body) page?.querySelector<HTMLElement>(`li a[href$="track=${song}"]`)?.focus({ preventScroll: true })
    })
  })
  // The row stays in view: when stepping through the list, and when coming back.
  $effect(() => {
    if (!shown || !detail) return
    void tick().then(() => page?.querySelector('.shown')?.scrollIntoView({ block: 'nearest' }))
  })
  /** The songs of the list as it is shown, for previous and next. */
  const songs = $derived((detail?.source === 'own' ? playable : items.flatMap((it) => (it.match.track && it.match.status !== 'missing' ? [it.match.track] : []))).map(asPlaying))

  const isPlaying = (fileId: number) => player.track?.id === fileId && player.playing

  function lengthDiff(it: MatchedItem): string {
    const a = it.duration_s
    const b = it.match.track?.duration_s
    if (a == null || b == null || Math.abs(a - b) < 5) return ''
    return `${b > a ? '+' : '−'}${f.duration(Math.abs(b - a))}`
  }
</script>

<div class={['desk', { beside: shown }]} style:--side={paneWidth('song', 'clamp(320px, 26vw, 420px)', 280, 560)}>
<div class="page" bind:this={page}>
  <button class="ghost back" onclick={onback}><ArrowLeft size={14} /> All playlists</button>

  {#if error && detail}<p class="error" role="alert">{error}</p>{/if}

  {#if detail?.source === 'own'}
    <OwnPlaylist {detail} {shown} onshow={showSong} onchange={(d) => { if (d.id === id) detail = d }} onreload={() => load(id)} ondeleted={onback} />
  {:else if detail}
    <PlaylistHead {detail} {covers}>
      {#snippet facts()}
        {detail!.source === 'csv' ? 'From a CSV file' : 'From Spotify'}{detail!.owner ? `, by ${detail!.owner}` : ''}, {tracks(total)}, imported {new Date(detail!.imported_at).toLocaleDateString()}{#if detail!.url}, <a href={detail!.url} target="_blank" rel="noreferrer">open in Spotify</a>{/if}
        <div class="have-it">
          <span><b>{mine}</b> of {total} in your library</span>
          <div><Coverage counts={detail!.counts} height={8} /></div>
        </div>
      {/snippet}
      {#snippet actions()}
        <button class="primary big" disabled={!playable.length} onclick={() => playFile(playable[0])}><PlayIcon playing={false} size={16} /> Play</button>
        <button class="big" onclick={() => exportToUsb([detail!.id])} disabled={!mine} title="Write this playlist to a USB stick for Pioneer players, without Rekordbox"><Usb size={17} /> Export to USB…</button>
        <button class="big" onclick={makeOwn} disabled={!mine} title="A copy you can edit, with the songs you own"><ListPlus size={17} /> Make my own…</button>
        <button class="big" disabled={checking || !mine} onclick={() => (checking = true)} title="Looks for cut-off files, dropouts, weak sound and bass that disappears in mono"><ShieldCheck size={17} /> Check for the club</button>
        <button class="big icon" aria-haspopup="menu" title="More" aria-label="More for this playlist" onclick={(e) => (menu = below(e))}><Ellipsis size={18} /></button>
      {/snippet}
    </PlaylistHead>
    {#if menu}<Menu {...menu} items={more} onclose={() => (menu = null)} />{/if}

    {#if checking}<div class="clubcheck"><ClubCheck playlists={[detail.id]} open /></div>{/if}
    <FlowSection points={flow} onpick={playPoint} />
    
    <div class="stick">
      <div class="tabs" role="tablist" aria-label="Show">
        <button role="tab" aria-selected={show === 'all'} class={{ on: show === 'all' }} onclick={() => (show = 'all')}>
          All <span class="n">{total}</span>
        </button>
        {#each ORDER as s (s)}
          {#if detail.counts[s]}
            <button role="tab" aria-selected={show === s} class={{ on: show === s }} title={STATUS[s].help} onclick={() => (show = s)}>
              <span class="dot" style:background={STATUS[s].fill}></span>{STATUS[s].label}
              <span class="n">{detail.counts[s]}</span>
            </button>
          {/if}
        {/each}
        {#if marked}
          <button role="tab" aria-selected={show === 'club'} class={{ on: show === 'club' }} title="The club check found something in these" onclick={() => (show = 'club')}>
            <TriangleAlert size={15} class="tone-warn" />May sound wrong <span class="n">{marked}</span>
          </button>
        {/if}
      </div>
      <span class="spacer"></span>
      <input class="find" type="search" placeholder="Find a song…" aria-label="Find a song in this playlist" bind:value={query} />
    </div>

    {#if show === 'club'}
      <p class="muted">When you export to USB, you can leave these out. To take them out for good, make your own playlist from this one.</p>
    {/if}
    {#if show === 'uncertain' && detail.counts.uncertain}
      <p class="hint"><CircleHelp size={17} /> Is it the same song? Listen, then say yes or no. Cratewise remembers the answer for every playlist.</p>
    {/if}

    <div class="fit">
    <ol class="rows" style:--thumb="{thumb}px">
      {#each items as it (it.position)}
        {@const st = it.match.status}
        {@const t = st === 'missing' ? null : it.match.track}
        {@const diff = differs(it)}
        <li class={['row', st, { sounds: !!t && player.track?.id === t.id, shown: !!t && shown === t.id }]} style:--tone={STATUS[st].color}>
          <span class="pos">{it.position + 1}</span>
          {#if t}<PlayCover trackId={t.has_artwork ? t.id : null} seed={it.artist} size={thumb} name={it.title ?? ''} on={isPlaying(t.id)} onclick={() => playFile(t)} />
          {:else}<span class="hole"></span>{/if}
          <div class="want">
            <div class="t">
              {#if t}<a href={href('playlists', { id, track: t.id })} aria-current={shown === t.id || undefined} title={t.path} onclick={(e) => { if (!e.ctrlKey && !e.shiftKey) { e.preventDefault(); showSong(t.id) } }}>{it.title}</a>{:else}{it.title}{/if}{#if it.mix}{' '}<span class="mix">{it.mix}</span>{/if} <HasCues id={t?.id} /> {#if show !== 'club'}<ClubMark found={mark(it)} />{/if}
            </div>
            <div class="a">{it.artist}</div>
          </div>

          <div class="note">
            {#if show === 'club'}<ClubMark long found={mark(it)} />
            {:else if st === 'missing'}
              {#if it.match.others.length}
                <div class="a">You own another version:</div>
                {#each it.match.others.slice(0, 2) as o (o.id)}
                  <div class="other">
                    <button class="icon" aria-label="Listen to {o.title} {o.mix ?? ''}" title="Listen" onclick={() => playFile(o)}><PlayIcon playing={isPlaying(o.id)} size={13} /></button>
                    <span class="clip">{o.title} <span class="mix">{o.mix ?? 'Original'}</span></span>
                    <button class="small" disabled={busy === it.position} onclick={() => decide(it, o.id, 'same')} title="Count this file for the playlist">Use it</button>
                  </div>
                {/each}
              {:else}
                <span class="state">Missing</span>
                {#if shop.get(it.position)}{@render buy(shop.get(it.position)!)}{/if}
              {/if}
            {:else if st === 'uncertain'}
              <span class="state">Is it this one?</span>
              <span class="a" title={it.match.reason}>{diff}</span>
            {:else if it.match.source === 'user'}
              <span class="state ok"><Check size={15} /> Confirmed by you</span>
              {#if diff}<span class="a">{diff}</span>{/if}
            {:else if diff}
              <span class="a" title={it.match.reason}>{#if st === 'owned_edit'}<span class="state">Other edit</span>{' '}{/if}Yours: {diff}</span>
            {/if}
          </div>

          <span class="num">{t?.bpm ? f.bpm(t.bpm) : ''}</span>
          <span>{#if t?.key_camelot}<KeyChip code={t.key_camelot} />{/if}</span>
          <span class="energy">{#if t?.energy != null}<EnergyMeter value={t.energy} />{/if}</span>
          <span class="muted fmt">{t ? fileFormat(t) : ''}</span>
          <span class="num muted">{f.duration(it.duration_s)}</span>

          <div class="acts">
            {#if st === 'uncertain' && t}
              <button class="small yes" disabled={busy === it.position} onclick={() => decide(it, t.id, 'same')}>Yes</button>
              <button class="small" disabled={busy === it.position} onclick={() => decide(it, t.id, 'not')}>No</button>
            {:else if it.match.source === 'user' && t}
              <button class="small ghost" disabled={busy === it.position} onclick={() => decide(it, t.id, 'clear')}>Undo</button>
            {:else if t}
              <button class="small ghost quiet" disabled={busy === it.position} title="This file is not that song"
                onclick={() => decide(it, t.id, 'not')}>Wrong file?</button
              >
            {:else}
              <button class="small ghost" aria-expanded={picking === it.position} onclick={() => openPick(it)}>{picking === it.position ? 'Close' : 'Pick a file…'}</button>
            {/if}
          </div>

          {#if picking === it.position}
            <div class="picker card">
              <input type="search" placeholder="Search your library" aria-label="Search your library" bind:value={pickQuery} oninput={search} />
              {#each pickResults as t (t.id)}
                <div class="pick">
                  <button class="icon" aria-label="Listen to {t.title}" title="Listen" onclick={() => play(t)}><PlayIcon playing={isPlaying(t.id)} size={13} /></button>
                  <span class="grow">{t.artist} – {t.title}{#if t.mix}<span class="mix"> {t.mix}</span>{/if}</span>
                  <span class="muted small">{f.duration(t.duration_s)}</span>
                  <button class="small primary" onclick={() => decide(it, t.id, 'same')}>This one</button>
                </div>
              {:else}
                <div class="muted small">No matching files.</div>
              {/each}
            </div>
          {/if}
        </li>
      {:else}
        <li class="muted empty">{query.trim() ? `No song here matches “${query.trim()}”.` : 'Nothing here.'}</li>
      {/each}
    </ol>
    </div>
  {:else}
    <Loading {error} onretry={() => load(id)} rows={8} />
  {/if}
</div>
{#if shown}
  <Splitter name="song" label="Width of the song panel" sizes="after" min={280} rest={560} />
  <PlaylistSong id={shown} {songs} onopen={showSong} onclose={closeSong} />
{/if}
</div>

{#snippet buy(r: MissingRow)}
  <span class="buy">
    <a href={r.beatport} target="_blank" rel="noopener noreferrer" title="Search on Beatport: {r.query}">Beatport</a>
    <a href={r.bandcamp} target="_blank" rel="noopener noreferrer" title="Search on Bandcamp: {r.query}">Bandcamp</a>
  </span>
{/snippet}

<style>
  .desk {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    height: 100%;
  }
  .desk.beside {
    grid-template-columns: minmax(0, 1fr) 1px var(--side);
  }
  .fit {
    container-type: inline-size;
  }
  .back {
    margin: 0 0 var(--s-5) calc(var(--s-5) * -1);
  }
  .have-it {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-top: var(--s-4);
  }
  .have-it b {
    color: var(--text);
  }
  .have-it > div {
    width: 220px;
  }
  .clubcheck {
    margin: var(--s-5) 0;
  }
  /* The filter stays in view: hundreds of songs, and always one click to "Missing". */
  .stick {
    position: sticky;
    top: calc(-1 * var(--s-7));
    z-index: 5;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3) 0;
    padding: var(--s-4) 0;
    background: var(--bg);
  }
  .stick .tabs {
    margin: 0;
    border: 0;
  }
  .n {
    font-variant-numeric: tabular-nums;
    font-size: var(--t-2);
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .spacer {
    flex: 1;
  }
  .find {
    width: 14rem;
  }
  .hint {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin: var(--s-3) 0 var(--s-4);
    color: var(--warn);
  }
  .rows {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    position: relative;
    display: grid;
    grid-template-columns: 32px var(--thumb) minmax(0, 1fr) minmax(0, 1fr) 48px 48px 40px 80px 48px 7.5rem;
    gap: 0 var(--s-5);
    align-items: center;
    min-height: var(--row);
    padding: var(--s-1) 0;
    border-bottom: 1px solid var(--border);
    /* Rows far outside the window cost nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto var(--row);
  }
  .row:hover {
    background: var(--surface);
  }
  .row.shown {
    background: var(--accent-row);
  }
  /* A click anywhere on the row shows the song: the title's link is stretched over it. What can
     be pressed lies above that. */
  .t a::after {
    content: '';
    position: absolute;
    inset: 0;
  }
  .t a:focus-visible {
    outline: none;
  }
  .t a:focus-visible::after {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .row > :global(button),
  .other,
  .buy,
  .acts,
  .picker {
    position: relative;
    z-index: 1;
  }
  /* Beside the song panel: what the panel says anyway goes, and the note moves below the title. */
  @container (max-width: 940px) {
    .row {
      grid-template-columns: 32px var(--thumb) minmax(0, 1fr) 48px 48px 48px 7.5rem;
    }
    .note {
      grid-area: 2 / 3 / 3 / -1;
    }
    .picker {
      grid-row: 3;
    }
    .energy,
    .fmt {
      display: none;
    }
  }
  /* A small window: the title needs the room, so the answers move below it too. */
  @container (max-width: 600px) {
    .row {
      grid-template-columns: 24px var(--thumb) minmax(0, 1fr) 40px 44px 44px;
      gap: 0 var(--s-4);
    }
    .row .acts {
      grid-area: 3 / 3 / 4 / -1;
      justify-content: flex-start;
    }
    .row .picker {
      grid-row: 4;
    }
    .row .quiet {
      display: none;
    }
  }
  .pos {
    text-align: right;
    font-variant-numeric: tabular-nums;
    color: var(--faint);
  }
  .hole {
    width: var(--thumb);
    height: var(--thumb);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius-sm);
  }
  .t,
  .a {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .t {
    font-weight: 600;
  }
  .t a {
    color: inherit;
    text-decoration: none;
  }
  .t a:hover {
    text-decoration: underline;
  }
  .sounds .t a {
    color: var(--accent);
  }
  .missing .t {
    color: var(--muted);
  }
  .a {
    min-width: 0;
    color: var(--muted);
    font-size: var(--t-2);
  }
  .mix {
    color: var(--muted);
    font-weight: 400;
  }
  :global([data-density='compact']) .want {
    display: flex;
    gap: var(--s-4);
    align-items: baseline;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .fmt {
    font-size: var(--t-2);
    white-space: nowrap;
  }
  .note {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 var(--s-5);
    min-width: 0;
    font-size: var(--t-2);
  }
  .state {
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
    font-weight: 600;
    color: var(--tone);
  }
  .state.ok {
    color: var(--ok);
  }
  .buy {
    display: inline-flex;
    gap: var(--s-4);
  }
  .buy a {
    display: inline-flex;
    align-items: center;
    min-height: 28px;
  }
  .other {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    width: 100%;
    min-width: 0;
  }
  .acts {
    display: flex;
    gap: var(--s-2);
    justify-content: flex-end;
  }
  .yes {
    background: var(--accent);
    color: var(--accent-text);
  }
  .yes:hover:not(:disabled) {
    background: var(--accent-hover);
  }
  .quiet {
    opacity: 0;
  }
  .row:hover .quiet,
  .quiet:focus-visible {
    opacity: 1;
  }
  .picker {
    grid-column: 3 / -1;
    display: grid;
    gap: var(--s-2);
    margin: var(--s-3) 0 var(--s-5);
    padding: var(--s-5);
  }
  .pick {
    display: flex;
    gap: var(--s-3);
    align-items: center;
  }
  .grow {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .empty {
    padding: var(--s-6) 0;
  }
</style>
