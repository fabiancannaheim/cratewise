<script lang="ts">
  // One playlist. Your own: OwnPlaylist. Imported: matched against the library (M9, docs/PLAN_V2.md).
  // Left: the song as Spotify has it. Right: your file, with one-click fixes.
  import Loading from './Loading.svelte'
  import { ArrowLeft, Heart, ListMusic, ClipboardList, Download, FileSpreadsheet, ListPlus, RefreshCw, Usb } from '@lucide/svelte'
  import { onMount } from 'svelte'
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
  import { fileFormat, ORDER, ownedShare, STATUS } from '../lib/match'
  import { play, player, type Neighbours, type Playing } from '../lib/player.svelte'
  import ClubCheck from './ClubCheck.svelte'
  import OwnPlaylist from './OwnPlaylist.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import Section from './Section.svelte'
  import Coverage from './Coverage.svelte'
  import Mosaic from './Mosaic.svelte'
  import ChartCard from './charts/ChartCard.svelte'
  import SetFlow, { type FlowPoint } from './charts/SetFlow.svelte'
  import { showKey } from '../lib/keys'
  import { exportToUsb } from '../lib/usb.svelte'
  import { ask } from '../lib/ask.svelte'
  import { createPlaylist } from '../lib/playlists'

  let { id, onback }: { id: number; onback: () => void } = $props()

  let detail = $state<PlaylistDetail | null>(null)
  let error = $state<string | null>(null)
  let show = $state<MatchStatus | 'all'>('all')
  let query = $state('')
  let busy = $state<number | null>(null) // position being saved
  let picking = $state<number | null>(null) // position with the library search open
  let pickQuery = $state('')
  let pickResults = $state<Track[]>([])

  $effect(() => {
    load(id)
  })

  let shop = $state<Map<number, MissingRow>>(new Map())
  let withUncertain = $state(false)
  let exporting = $state(false)

  async function load(pid: number) {
    error = null
    try {
      detail = await api.get<PlaylistDetail>(`/api/playlists/${pid}`)
      if (detail.source === 'own') return
      const m = await api.get<{ items: MissingRow[] }>(`/api/playlists/${pid}/missing`)
      shop = new Map(m.items.map((r) => [r.position, r]))
    } catch (e) {
      error = errorText(e)
    }
  }

  // ---- M10: export for Rekordbox, shopping list, refresh

  const exportCount = $derived(
    detail ? detail.counts.owned + detail.counts.owned_edit + (withUncertain ? detail.counts.uncertain : 0) : 0,
  )

  async function exportM3u8() {
    if (!detail) return
    exporting = true
    try {
      const h = await download(`/api/playlists/${detail.id}/export.m3u8`, { uncertain: withUncertain })
      const n = Number(h.get('X-Cratewise-Tracks') ?? 0)
      const skipped = Number(h.get('X-Cratewise-Skipped') ?? 0)
      toast(
        `Saved ${n} track${n === 1 ? '' : 's'} to your Downloads folder. In Rekordbox: File → Import → Import Playlist.` +
          (skipped ? ` ${skipped} file${skipped === 1 ? ' was' : 's were'} not found (moved?): scan again.` : ''),
        { tone: skipped ? 'error' : 'ok', timeout: 12000 },
      )
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      exporting = false
    }
  }

  async function copyShopping() {
    if (!detail) return
    try {
      const m = await api.get<{ text: string; items: MissingRow[] }>(`/api/playlists/${detail.id}/missing`, {
        uncertain: withUncertain,
      })
      await navigator.clipboard.writeText(m.text)
      toast(`Copied ${m.items.length} track${m.items.length === 1 ? '' : 's'} to buy.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function downloadCsv() {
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
    const n = detail.counts.owned + detail.counts.owned_edit
    const name = await ask({
      title: 'Make your own playlist',
      text: `It starts with the ${n} song${n === 1 ? '' : 's'} you own. You can add, remove and reorder tracks there; this one stays as it is.`,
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

  let stopWaiting = () => {}
  onMount(() => () => stopWaiting())

  const items = $derived.by(() => {
    if (!detail) return []
    const q = query.trim().toLowerCase()
    return detail.items.filter(
      (it) =>
        (show === 'all' || it.match.status === show) &&
        (!q || `${it.artist} ${it.title} ${it.mix ?? ''}`.toLowerCase().includes(q)),
    )
  })

  const total = $derived(detail ? detail.items.length : 0)

  // Set flow: every song in playlist order, with your file's BPM / key / energy.
  const flow = $derived<FlowPoint[]>(
    (detail?.items ?? []).map((it) => {
      const t = it.match.status !== 'missing' ? it.match.track : null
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
  const covers = $derived(
    [...new Set((detail?.items ?? []).flatMap((it) => (it.match.status !== 'missing' && it.match.track?.has_artwork ? [it.match.track.id] : [])))].slice(0, 4),
  )
  function playPoint(p: FlowPoint) {
    const it = detail?.items.find((x) => x.position === p.position)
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
        pickResults = (await api.get<TrackPage>('/api/tracks', { q, limit: 8 })).items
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

  const isPlaying = (fileId: number) => player.track?.id === fileId && player.playing

  function lengthDiff(it: MatchedItem): string {
    const a = it.duration_s
    const b = it.match.track?.duration_s
    if (a == null || b == null || Math.abs(a - b) < 5) return ''
    return `${b > a ? '+' : '−'}${f.duration(Math.abs(b - a))}`
  }
</script>

<div class="view">
  <button class="ghost back" onclick={onback}><ArrowLeft size={14} /> All playlists</button>

  {#if error && detail}<p class="error" role="alert">{error}</p>{/if}

  {#if detail?.source === 'own'}
    <OwnPlaylist {detail} onchange={(d) => (detail = d)} onreload={() => load(id)} ondeleted={onback} />
  {:else if detail}
    <header>
      {#if detail.image_url}
        <img class="cover" src={detail.image_url} alt="" />
      {:else if covers.length}
        <div class="cover mosaic"><Mosaic ids={covers} size={112} radius="10px" /></div>
      {:else}
        <div class="cover placeholder">{#if detail.source === 'spotify_liked'}<Heart size={40} />{:else}<ListMusic size={40} />{/if}</div>
      {/if}
      <div class="head-text">
        <div class="kicker">{detail.source === 'csv' ? 'CSV playlist' : 'Spotify playlist'}</div>
        <h1>{detail.name}</h1>
        <div class="muted meta">
          {detail.owner ? `by ${detail.owner} · ` : ''}{f.count(total)} tracks · imported {f.date(detail.imported_at)}
          {#if detail.url}· <a href={detail.url} target="_blank" rel="noreferrer">open in Spotify ↗</a>{/if}
        </div>
      </div>
      <div class="actions">
        <button class="primary" onclick={() => exportToUsb([detail!.id])} disabled={!exportCount}
          title="Write this playlist to a USB stick for Pioneer players, without Rekordbox"
          ><Usb size={15} /> Export to USB…</button
        >
        <button onclick={makeOwn} disabled={!(detail.counts.owned + detail.counts.owned_edit)}
          title="A copy you can edit, with the songs you own"><ListPlus size={15} /> Make my own…</button
        >
        <button onclick={exportM3u8} disabled={exporting || !exportCount}
          title="An M3U8 playlist file with your files in playlist order"
          ><Download size={15} /> Export for Rekordbox ({exportCount})</button
        >
        <button onclick={copyShopping} disabled={!(detail.counts.missing || (withUncertain && detail.counts.uncertain))}
          title="Copy the tracks to buy as text"><ClipboardList size={15} /> Copy shopping list</button
        >
        <button class="icon" onclick={downloadCsv} title="Shopping list as CSV (with Beatport / Bandcamp links)"
          aria-label="Download the shopping list as CSV"><FileSpreadsheet size={16} /></button
        >
        {#if detail.source !== 'csv'}
          <button class="icon" onclick={refresh} disabled={refreshing} title="Get changes from Spotify"
            aria-label="Refresh from Spotify"><RefreshCw size={16} class={refreshing ? 'spin' : ''} /></button
          >
        {/if}
        {#if detail.counts.uncertain}
          <label class="small muted check"
            ><input type="checkbox" bind:checked={withUncertain} /> include the {detail.counts.uncertain} to check</label
          >
        {/if}
      </div>
      <div class="score">
        <div class="pct">{Math.round(ownedShare(detail.counts) * 100)}<span>%</span></div>
        <div class="muted small">in your library</div>
      </div>
    </header>

    {#if exportCount}{#key detail.id}<div class="clubcheck"><ClubCheck playlists={[detail.id]} /></div>{/key}{/if}

    <div class="summary stick">
      <Coverage counts={detail.counts} height={12} active={show === 'all' ? null : show} onpick={(s) => (show = show === s ? 'all' : s)} />
      <div class="filter">
        <div class="tabs" role="tablist" aria-label="Show">
        <button role="tab" aria-selected={show === 'all'} class={{ on: show === 'all' }} onclick={() => (show = 'all')}>
          All <span class="n">{total}</span>
        </button>
        {#each ORDER as s (s)}
          <button
            role="tab"
            aria-selected={show === s}
            class={{ on: show === s }}
            title={STATUS[s].help}
            onclick={() => (show = s)}
            disabled={!detail.counts[s]}
          >
            <span class="dot" style:background={STATUS[s].fill}></span>{STATUS[s].label}
            <span class="n">{detail.counts[s]}</span>
          </button>
        {/each}
        </div>
        <span class="spacer"></span>
        <input class="find" placeholder="Filter…" aria-label="Filter the tracks" bind:value={query} />
      </div>
    </div>

    {#if flow.some((p) => p.bpm !== null)}
      <Section id="playlist.flow" title="Set flow">
        <ChartCard
          title="Tempo, key and energy"
          subtitle="Your files in playlist order. Handy to turn a playlist into a DJ set."
          head={['#', 'Track', 'BPM', 'Key', 'Energy']}
          rows={flow.map((p) => [
            p.position + 1,
            p.label,
            p.bpm !== null ? Math.round(p.bpm) : '–',
            p.key ? showKey(p.key) : '–',
            p.energy !== null ? (p.energy * 10).toFixed(1) : '–',
          ])}
        >
          <SetFlow points={flow} onpick={playPoint} />
        </ChartCard>
      </Section>
    {/if}

    {#if show === 'uncertain' && detail.counts.uncertain}
      <p class="hint">Is it the same song? Click <strong>Yes</strong> or <strong>No</strong>. Cratewise remembers the answer for every playlist.</p>
    {/if}

    <div class="row columns"><span></span><span>In the playlist</span><span></span><span class="mine"><span class="gap" aria-hidden="true"></span>Your file</span></div>
    <ol class="rows">
      {#each items as it (it.position)}
        <li class={['row', it.match.status]} style:--tone={STATUS[it.match.status].color}>
          <span class="pos muted">{it.position + 1}</span>
          <div class="want">
            <div class="t">{it.title}{#if it.mix}<span class="mix"> {it.mix}</span>{/if}</div>
            <div class="a muted">{it.artist}</div>
          </div>
          <span class="len muted">{f.duration(it.duration_s)}</span>

          <div class="have">
            <span class="pill" title={STATUS[it.match.status].help}>{it.match.source === 'user' ? 'Confirmed' : STATUS[it.match.status].short}</span>
            {#if it.match.track}
              <button class={['play', { playing: isPlaying(it.match.track.id) }]} title="Play your file" aria-label="Play" onclick={() => playFile(it.match.track!)}
                ><PlayIcon playing={isPlaying(it.match.track.id)} size={13} /></button
              >
              <div class="file" title={it.match.track.path}>
                <div class="t">
                  {it.match.track.title}{#if it.match.track.mix}<span class="mix"> {it.match.track.mix}</span>{/if}
                </div>
                <div class="a muted">
                  {it.match.track.artist} · <span class="fmt">{fileFormat(it.match.track)}</span>
                  · {f.duration(it.match.track.duration_s)}{#if lengthDiff(it)}<span class="diff"> ({lengthDiff(it)})</span>{/if}
                  {#if it.match.status !== 'owned' || it.match.source === 'user'}<span class="why"> · {it.match.reason}</span>{/if}
                </div>
              </div>
            {:else if it.match.others.length}
              <div class="file">
                <div class="a muted">You own another version:</div>
                {#each it.match.others.slice(0, 2) as o (o.id)}
                  <div class="other">
                    <button class="play small" aria-label="Play" onclick={() => playFile(o)}><PlayIcon playing={isPlaying(o.id)} size={11} /></button>
                    <span>{o.title} <span class="mix">{o.mix ?? 'Original'}</span></span>
                    <button class="small" disabled={busy === it.position} onclick={() => decide(it, o.id, 'same')}
                      title="Count this file for the playlist">Use it</button
                    >
                  </div>
                {/each}
              </div>
            {:else}
              <div class="file muted">Not found</div>
            {/if}
            {#if it.match.status === 'missing' && shop.get(it.position)}
              {@render buy(shop.get(it.position)!)}
            {/if}
          </div>

          <div class="acts">
            {#if it.match.status === 'uncertain' && it.match.track}
              <button class="small yes" disabled={busy === it.position} onclick={() => decide(it, it.match.track!.id, 'same')}>Yes</button>
              <button class="small no" disabled={busy === it.position} onclick={() => decide(it, it.match.track!.id, 'not')}>No</button>
            {:else if it.match.source === 'user' && it.match.track}
              <button class="link small" disabled={busy === it.position} onclick={() => decide(it, it.match.track!.id, 'clear')}>Undo</button>
            {:else if it.match.track}
              <button class="link small quiet" disabled={busy === it.position} title="This file is not that song"
                onclick={() => decide(it, it.match.track!.id, 'not')}>Wrong file?</button
              >
            {:else}
              <button class="link small" onclick={() => openPick(it)}>{picking === it.position ? 'Close' : 'Pick a file…'}</button>
            {/if}
          </div>

          {#if picking === it.position}
            <div class="picker card">
              <input placeholder="Search your library" bind:value={pickQuery} oninput={search} />
              {#each pickResults as t (t.id)}
                <div class="pick">
                  <button class="play small" aria-label="Play" onclick={() => play(t)}><PlayIcon playing={isPlaying(t.id)} size={11} /></button>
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
        <li class="muted empty">Nothing here.</li>
      {/each}
    </ol>
  {:else}
    <Loading {error} onretry={() => load(id)} rows={8} />
  {/if}
</div>

{#snippet buy(r: MissingRow)}
  <span class="buy small">
    <a href={r.beatport} target="_blank" rel="noopener noreferrer" title="Search on Beatport: {r.query}">Beatport ↗</a>
    <a href={r.bandcamp} target="_blank" rel="noopener noreferrer" title="Search on Bandcamp: {r.query}">Bandcamp ↗</a>
  </span>
{/snippet}

<style>
  .clubcheck {
    margin: var(--s-5) 0;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    align-items: center;
    align-self: flex-end;
    justify-content: flex-end;
    max-width: 440px;
  }
  .actions button {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  .check {
    display: inline-flex;
    gap: var(--s-2);
    align-items: center;
  }
  .buy {
    display: inline-flex;
    flex-direction: column;
    gap: var(--s-1);
    flex-shrink: 0;
    white-space: nowrap;
  }
  .actions :global(.spin) {
    animation: spin var(--slow) linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .back {
    margin: 0 0 var(--s-5) calc(var(--s-5) * -1);
  }
  header {
    display: flex;
    gap: var(--s-6);
    align-items: flex-end;
    margin-bottom: var(--s-5);
  }
  .cover {
    width: 112px;
    height: 112px;
    border-radius: var(--radius-lg);
    object-fit: cover;
    box-shadow: var(--shadow);
    flex-shrink: 0;
  }
  .mosaic {
    overflow: hidden;
  }
  .placeholder {
    display: grid;
    place-items: center;
    font-size: var(--t-6);
    color: var(--muted);
    background: var(--surface-4);
  }
  .head-text {
    flex: 1;
    min-width: 0;
  }
  .kicker {
    font-size: var(--t-2);
    color: var(--muted);
  }
  h1 {
    font-size: var(--t-5);
    margin: var(--s-1) 0 var(--s-2);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .score {
    text-align: right;
  }
  .pct {
    font-size: var(--t-6);
    font-weight: 700;
    line-height: 1;
    font-variant-numeric: tabular-nums;
    color: var(--ok);
  }
  .pct span {
    font-size: var(--t-4);
    margin-left: var(--s-1);
  }
  .summary {
    margin-bottom: var(--s-5);
  }
  /* Bar and filter stay in view: hundreds of songs, and always one click to "Missing". */
  .stick {
    position: sticky;
    top: calc(-1 * var(--s-7));
    z-index: 5;
    padding-top: var(--s-4);
    background: var(--bg);
  }
  .filter {
    display: flex;
    align-items: center;
    margin-top: var(--s-4);
  }
  .filter .tabs {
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
    width: 12rem;
  }
  .hint {
    margin: 0 0 var(--s-4);
    color: var(--warn);
  }
  .rows {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    display: grid;
    grid-template-columns: 2.2rem minmax(0, 1fr) 3.2rem minmax(0, 1.25fr) 7rem;
    gap: var(--s-5);
    align-items: center;
    padding: var(--s-3) var(--s-4) var(--s-3) var(--s-3);
    border-bottom: 1px solid var(--border);
    /* Rows far outside the window cost nothing. */
    content-visibility: auto;
    contain-intrinsic-height: auto 50px;
  }
  .columns,
  .columns:hover {
    padding-block: var(--s-2);
    background: none;
    color: var(--faint);
  }
  .gap {
    flex: none;
    width: calc(7.3rem + var(--s-4));
  }
  .mine {
    display: flex;
    gap: var(--s-4);
  }
  .row:hover {
    background: color-mix(in srgb, var(--surface-2) 60%, transparent);
  }
  .row.missing .want .t {
    color: color-mix(in srgb, var(--text) 75%, var(--muted));
  }
  .pos {
    text-align: right;
    font-variant-numeric: tabular-nums;
    font-size: var(--t-2);
  }
  .t {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 500;
  }
  .a {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: var(--t-2);
  }
  .mix {
    color: var(--muted);
    font-weight: 400;
    margin-left: var(--s-2);
  }
  .len {
    font-variant-numeric: tabular-nums;
    text-align: right;
    font-size: var(--t-2);
  }
  .have {
    display: flex;
    gap: var(--s-4);
    align-items: center;
    min-width: 0;
  }
  .pill {
    flex-shrink: 0;
    width: 5.4rem;
    text-align: center;
    font-size: var(--t-2);
    padding: 1px 0;
    border-radius: var(--r-full);
    color: var(--tone);
    background: color-mix(in srgb, var(--tone) 14%, transparent);
  }
  .file {
    min-width: 0;
    flex: 1;
  }
  .diff,
  .why {
    color: var(--muted);
    font-style: italic;
  }
  .play {
    width: 1.9rem;
    height: 1.9rem;
    border-radius: 50%;
    padding: 0;
    flex-shrink: 0;
    font-size: var(--t-2);
  }
  .play.small {
    width: 1.5rem;
    height: 1.5rem;
    font-size: var(--t-2);
  }
  .play.playing {
    background: var(--accent);
    color: var(--accent-text);
  }
  .other {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    font-size: var(--t-2);
    margin-top: var(--s-1);
  }
  .acts {
    display: flex;
    gap: var(--s-2);
    justify-content: flex-end;
  }
  .yes {
    border-color: var(--ok);
    color: var(--ok);
  }
  .no {
    border-color: var(--missing);
    color: var(--missing);
  }
  .quiet {
    color: var(--muted);
    opacity: 0;
  }
  .row:hover .quiet,
  .quiet:focus-visible {
    opacity: 1;
  }
  .picker {
    grid-column: 2 / -1;
    padding: var(--s-4);
    display: grid;
    gap: var(--s-2);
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
    padding: var(--s-5);
  }
</style>
