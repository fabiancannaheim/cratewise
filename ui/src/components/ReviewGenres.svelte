<script lang="ts">
  // Genre suggestions waiting for an answer (M15, M24): from similar tracks in the library,
  // the sound models, or the tempo ("Slow House?" for a House track at 105 BPM). Genres on
  // the left with their number of tracks, the tracks of one genre on the right: tick some or
  // answer all at once.
  import { Check, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { refreshCounts } from '../lib/counts.svelte'
  import { plural } from '../lib/format'
  import { genreChange, whyGenre } from '../lib/genres.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import PlayIcon from './PlayIcon.svelte'

  type Group = { genre_id: number; name: string; tracks: number }
  type Item = {
    track_id: number
    genre_id: number
    name: string
    source: string
    raw_name: string | null
    artist: string | null
    title: string | null
    mix: string | null
    bpm: number | null
    duration_s: number | null
    has_artwork: number | null
    genre_names: string | null
    filename: string
  }

  let { onchanged }: { onchanged: () => void } = $props()

  const PAGE = 100
  const ASK_FROM = 20 // so many answers at once are confirmed first
  const SEND = 2000 // tracks per request

  let groups = $state<Group[]>([])
  let find = $state('')
  let current = $state<number | null>(null)
  let items = $state<Item[]>([])
  let ids = $state<number[]>([])
  let ticked = $state(new Set<number>())
  let last = -1 // for Shift+click
  let busy = $state(false)
  let error = $state<string | null>(null)
  let listEl = $state<HTMLElement>()

  const group = $derived(groups.find((g) => g.genre_id === current) ?? null)
  const shown = $derived(groups.filter((g) => g.name.toLowerCase().includes(find.trim().toLowerCase())))
  const targets = $derived(ticked.size ? [...ticked] : ids)

  async function load() {
    try {
      const before = groups.findIndex((g) => g.genre_id === current)
      groups = await api.get<Group[]>('/api/genres/suggestions/groups')
      error = null
      if (!groups.length) return
      // This genre is done: go on with the one that took its place.
      if (!groups.some((g) => g.genre_id === current)) await open(groups[Math.min(Math.max(before, 0), groups.length - 1)].genre_id)
      else await loadItems(items.length)
    } catch (e) {
      error = errorText(e)
    }
  }

  const page = (limit: number, offset = 0) =>
    api.get<{ items: Item[]; ids: number[] }>('/api/genres/suggestions', { genre_id: current, limit, offset })

  async function loadItems(keep: number) {
    const genre = current
    const r = await page(Math.min(500, Math.max(PAGE, keep)))
    if (genre !== current) return // another genre was picked meanwhile
    items = r.items
    ids = r.ids
    ticked = new Set([...ticked].filter((id) => r.ids.includes(id)))
  }

  async function open(id: number) {
    current = id
    items = []
    ids = []
    ticked = new Set()
    last = -1
    listEl?.scrollTo(0, 0)
    try {
      await loadItems(0)
    } catch (e) {
      error = errorText(e)
    }
  }

  async function more() {
    const genre = current
    const r = await page(PAGE, items.length)
    if (genre !== current) return
    const have = new Set(items.map((i) => i.track_id))
    items = [...items, ...r.items.filter((i) => !have.has(i.track_id))]
  }

  onMount(() => {
    load()
    return whenJobFinishes(load)
  })

  function tick(e: MouseEvent, i: number) {
    const on = (e.currentTarget as HTMLInputElement).checked
    const next = new Set(ticked)
    const [a, b] = e.shiftKey && last >= 0 ? [Math.min(last, i), Math.max(last, i)] : [i, i]
    for (const it of items.slice(a, b + 1)) {
      if (on) next.add(it.track_id)
      else next.delete(it.track_id)
    }
    ticked = next
    last = i
  }

  async function decide(tracks: number[], yes: boolean) {
    if (!group || busy) return
    const { genre_id, name } = group
    const n = plural(tracks.length, 'track')
    if (
      tracks.length >= ASK_FROM &&
      !(await ask({
        title: yes ? `Add ${name} to ${n}?` : `Not ${name}, for ${n}?`,
        text: yes ? 'Only in Cratewise: your files stay as they are.' : 'Cratewise won’t suggest this genre for them again.',
        action: yes ? `Yes, ${name}` : `No, not ${name}`,
      }))
    )
      return
    busy = true
    await genreChange(
      async () => {
        for (let i = 0; i < tracks.length; i += SEND)
          await api.put('/api/tracks/genres', { track_ids: tracks.slice(i, i + SEND), genre_id, verdict: yes ? 'accepted' : 'rejected' })
      },
      yes ? `${name} added to ${n}.` : `Not ${name}: ${n}.`,
    )
    await load()
    busy = false
    onchanged()
    refreshCounts()
  }

  const asPlaying = (i: Item): Playing => ({
    id: i.track_id,
    artist: i.artist,
    title: i.title ?? i.filename,
    mix: i.mix,
    duration_s: i.duration_s,
    has_artwork: i.has_artwork,
  })
  const list = $derived(fromList(items.map(asPlaying)))
</script>

{#if error}<p class="error">{error}</p>{/if}
<div class="layout">
  <nav aria-label="Genres">
    {#if groups.length > 12}<input type="search" placeholder="Find a genre…" aria-label="Find a genre" bind:value={find} />{/if}
    <div class="scroll">
      {#each shown as g (g.genre_id)}
        <button class={{ on: g.genre_id === current }} aria-current={g.genre_id === current ? 'true' : undefined} onclick={() => open(g.genre_id)}>
          <span class="name">{g.name}</span><span class="num muted">{g.tracks.toLocaleString()}</span>
        </button>
      {:else}<p class="muted">{groups.length ? 'No such genre here.' : ''}</p>{/each}
    </div>
  </nav>

  {#if group}
    <div class="main">
      <div class="bar">
        <h2>Are these <a href={href('genres', { g: group.genre_id })}>{group.name}</a>?</h2>
        <span class="muted">{ticked.size ? `${ticked.size.toLocaleString()} of ${plural(ids.length, 'track')} ticked` : `${plural(group.tracks, 'track')}, the surest first`}</span>
        <span class="spacer"></span>
        {#if ticked.size}<button class="ghost" onclick={() => (ticked = new Set())}>Untick</button>{/if}
        <button class="primary" disabled={busy || !targets.length} onclick={() => decide(targets, true)}><Check size={14} /> {ticked.size ? `Yes to ${ticked.size.toLocaleString()}` : 'Yes to all'}</button>
        <button disabled={busy || !targets.length} onclick={() => decide(targets, false)}><X size={14} /> {ticked.size ? `No to ${ticked.size.toLocaleString()}` : 'No to all'}</button>
      </div>
      <div class="scroll" bind:this={listEl}>
        <table class="plain">
          <thead><tr><th><span class="sr-only">Tick</span></th><th><span class="sr-only">Listen</span></th><th>Track</th><th>Genre now</th><th>Why</th><th class="num">BPM</th><th><span class="sr-only">Decide</span></th></tr></thead>
          <tbody>
            {#each items as it, i (it.track_id)}
              {@const name = it.title ?? it.filename}
              {@const playing = player.track?.id === it.track_id && player.playing}
              <tr class={{ sel: ticked.has(it.track_id) }}>
                <td><input type="checkbox" checked={ticked.has(it.track_id)} aria-label="Tick {name}" onclick={(e) => tick(e, i)} /></td>
                <td><button class="icon" title="Listen" aria-label="Listen to {name}" onclick={() => play(asPlaying(it), { list })}><PlayIcon {playing} size={13} /></button></td>
                <td class="clip"><a href={href('library', { track: it.track_id })} title={it.filename}>{it.artist ?? '?'} – {name}{#if it.mix}{' '}<span class="muted">{it.mix}</span>{/if}</a></td>
                <td class="muted small clip" title={it.genre_names}>{it.genre_names ?? 'none'}</td>
                <td class="muted small clip" title={whyGenre(it)}>{whyGenre(it)}</td>
                <td class="num">{it.bpm ? Math.round(it.bpm) : ''}</td>
                <td class="act">
                  <button class="small" disabled={busy} aria-label={`Yes, ${name} is ${group.name}`} onclick={() => decide([it.track_id], true)}><Check size={13} /> Yes</button>
                  <button class="small" disabled={busy} aria-label={`No, ${name} is not ${group.name}`} onclick={() => decide([it.track_id], false)}><X size={13} /> No</button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
        {#if items.length && items.length < ids.length}<button class="more" onclick={more}>Show more ({(ids.length - items.length).toLocaleString()} left)</button>{/if}
      </div>
    </div>
  {/if}
</div>

<style>
  .layout {
    display: grid;
    grid-template-columns: 230px minmax(0, 1fr);
    gap: var(--s-6);
    height: 100%;
  }
  nav,
  .main {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    min-width: 0;
    min-height: 0;
  }
  .scroll {
    flex: 1;
    min-height: 0;
    padding-bottom: var(--s-6);
    overflow: auto;
  }
  nav button {
    display: flex;
    justify-content: space-between;
    gap: var(--s-3);
    width: 100%;
    background: none;
    text-align: left;
  }
  nav button:hover:not(:disabled) {
    background: var(--surface-2);
  }
  nav button.on {
    background: var(--accent-row);
    box-shadow: inset 3px 0 0 var(--accent);
    font-weight: 600;
  }
  .name,
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  h2 {
    margin: 0;
    font-size: var(--t-5);
  }
  .spacer {
    flex: 1;
  }
  table {
    table-layout: fixed;
  }
  thead th {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--bg);
  }
  th:nth-child(1) {
    width: 2.25rem;
  }
  th:nth-child(2) {
    width: 2.5rem;
  }
  th:nth-child(4) {
    width: 20%;
  }
  th:nth-child(5) {
    width: 10rem;
  }
  th:nth-child(6) {
    width: 3.5rem;
  }
  th:nth-child(7) {
    width: 9.5rem;
  }
  table.plain td {
    padding: var(--s-2) var(--s-3);
  }
  .sel td {
    background: var(--accent-row);
  }
  td a {
    color: var(--text);
    text-decoration: none;
  }
  td a:hover {
    text-decoration: underline;
  }
  table.plain .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  table.plain .act {
    text-align: right;
    white-space: nowrap;
  }
  .more {
    margin-top: var(--s-5);
  }
</style>
