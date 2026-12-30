<script lang="ts">
  // Songs as facts only, from any address that answers with pages: a friend's library, or what
  // my own file would hold. Only the visible rows exist, as in the library's table. Nothing can
  // be edited here, and only my own copy of a song played.
  import { untrack, type Snippet } from 'svelte'
  import { api, ApiError, errorText } from '../lib/api'
  import { Check, ListPlus, ShoppingBag, Undo2, X } from '@lucide/svelte'
  import * as f from '../lib/format'
  import type { Facts } from '../lib/friends.svelte'
  import { play, player, toggle } from '../lib/player.svelte'
  import { ROW as ROWS, ui } from '../lib/ui.svelte'
  import { showKey } from '../lib/keys'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import Loading from './Loading.svelte'
  import PlayIcon from './PlayIcon.svelte'

  let {
    url,
    params = {},
    sort,
    desc = false,
    onsort,
    label,
    isrc = false,
    onwant,
    onanswer,
    judge = false,
    reasons = false,
    stamp = 0,
    ontotal,
    ongone,
    empty,
  }: {
    url: string
    params?: Record<string, string | number | boolean>
    sort?: string
    desc?: boolean
    /** Without it the columns are plain names. */
    onsort?: (by: string) => void
    label: string
    /** Show the recording number too. */
    isrc?: boolean
    /** Show what I have of each song, and put songs on the shopping list or take them off: the
     * answer is the song's number there, null when it is off. */
    onwant?: (song: Facts) => Promise<number | null | undefined>
    /** Remember whether my file is their song: the answer is the song as it is now. */
    onanswer?: (song: Facts, track: number, verdict: 'same' | 'not' | 'clear') => Promise<Facts | undefined>
    /** Ask that about every song. */
    judge?: boolean
    /** Say why a song suits my library, in place of what I have of it. */
    reasons?: boolean
    /** Another number: read the shown rows again, staying where the list is. */
    stamp?: number
    ontotal?: (n: number) => void
    /** The list no longer exists on the server. */
    ongone?: () => void
    empty: Snippet
  } = $props()

  type Col = { id: string; name: string; width: number; right?: boolean; text?: (s: Facts) => string }
  const names = (g: Facts['genres']) => (Array.isArray(g) ? g.join(', ') : (g ?? ''))
  const COLS: Col[] = [
    { id: 'genres', name: 'Genre', width: 170, text: (s) => names(s.genres) },
    { id: 'bpm', name: 'BPM', width: 64, right: true, text: (s) => f.bpm(s.bpm) },
    { id: 'key', name: 'Key', width: 58 },
    { id: 'energy', name: 'Energy', width: 72 },
    { id: 'duration', name: 'Length', width: 68, right: true, text: (s) => f.duration(s.duration) },
    { id: 'album', name: 'Album', width: 170, text: (s) => s.album ?? '' },
    { id: 'label', name: 'Label', width: 140, text: (s) => s.label ?? '' },
    { id: 'year', name: 'Year', width: 58, right: true, text: (s) => (s.year ? String(s.year) : '') },
    { id: 'format', name: 'Format', width: 70, text: (s) => (s.format ?? '').toUpperCase() },
    { id: 'isrc', name: 'ISRC', width: 130, text: (s) => s.isrc ?? '' },
  ]
  const cols = $derived(COLS.filter((c) => (c.id !== 'isrc' || isrc) && !(judge && ['genres', 'album', 'label'].includes(c.id))))
  function mine(s: Facts): string {
    if (s.have === 'owned') return 'I have it'
    if (s.have === 'owned_edit') return `Another edit: ${s.note}`
    if (s.have === 'uncertain') return `Maybe: ${s.note}`
    if (s.wanted) return 'On my list'
    return s.have === 'missing' && s.note ? `Only the ${s.note}` : ''
  }
  function why(s: Facts): string {
    const parts = (s.why ?? []).map((w) => (w.kind === 'artist' ? `${f.count(w.songs)} by ${w.name}` : w.kind === 'label' ? `${f.count(w.songs)} on ${w.name}` : `${f.count(w.songs)} in ${w.name}`))
    if (s.have === 'missing' && s.note) parts.unshift(`the ${s.note}`)
    return [s.wanted ? 'On my list' : '', parts.length ? `You have ${parts.join(', ')}` : ''].filter(Boolean).join(' · ')
  }
  const about = (s: Facts) => (reasons ? why(s) : mine(s))
  let busy = $state<number | null>(null)
  async function want(s: Facts) {
    busy = s.id ?? null
    const now = await onwant!(s)
    if (now !== undefined) s.wanted = now
    busy = null
    version++
  }
  // An answered song stays where it is until the list is opened again: a slip is put right by
  // pressing the button once more, and the focus doesn't jump.
  let answered = false // since the list was opened
  async function answer(s: Facts, track: number, verdict: 'same' | 'not') {
    if (busy !== null) return
    answered = true
    busy = s.id ?? null
    const got = await onanswer!(s, track, s.said?.verdict === verdict ? 'clear' : verdict)
    if (got) Object.assign(s, got, { my: got.my ?? s.my })
    busy = null
    version++
  }
  function listen(s: Facts) {
    if (player.track?.id === s.my!.id) toggle()
    else play(s.my!)
  }
  const wide = $derived(judge ? 560 : reasons ? 320 : 170)
  const grid = $derived(`minmax(250px, 1fr) ${onwant ? `52px ${wide}px ` : ''}${cols.map((c) => `${c.width}px`).join(' ')}`)
  const least = $derived(250 + (onwant ? 52 + wide : 0) + cols.reduce((n, c) => n + c.width, 0))

  const PAGE = 200
  const ROW = $derived(ROWS[ui.density])
  let pages = new Map<number, Facts[]>()
  let loading = new Set<number>()
  let run = 0
  let version = $state(0)
  let total = $state<number | null>(null)
  let error = $state<string | null>(null)
  let top = $state(0)
  let height = $state(600)
  let box: HTMLDivElement | undefined = $state()

  const query = $derived({ ...params, ...(sort ? { sort, desc } : {}) })
  const asked = $derived(url + JSON.stringify(query))

  async function load(p: number) {
    if (pages.has(p) || loading.has(p)) return
    loading.add(p)
    const mine = run
    try {
      const got = await api.get<{ items: Facts[]; total: number }>(url, { ...query, limit: PAGE, offset: p * PAGE })
      if (mine !== run) return
      pages.set(p, got.items)
      total = got.total
      error = null
      ontotal?.(got.total)
      version++
    } catch (e) {
      if (mine !== run) return
      if (e instanceof ApiError && e.status === 410 && ongone) ongone()
      else error = errorText(e)
    } finally {
      if (mine === run) loading.delete(p)
    }
  }

  let shown = ''
  $effect(() => {
    void asked
    untrack(() => {
      // Sorting and searching keep the old rows until the new ones are there. Songs of another
      // library must go at once: their numbers mean other songs in this one.
      if (shown !== url) {
        shown = url
        total = null
        version++
      }
      run++
      answered = false
      pages = new Map()
      loading = new Set()
      if (box) box.scrollTop = 0
      top = 0
      void load(0)
    })
  })

  let seen = untrack(() => stamp)
  $effect(() => {
    if (stamp === seen) return
    seen = stamp
    // The songs would move up under the pointer, and the next answer would go to the wrong one.
    if (answered) return
    run++
    pages = new Map()
    loading = new Set()
    version++
    // No rows yet, or none at all: nothing below asks for the first ones.
    if (!untrack(() => total)) untrack(() => void load(0))
  })

  const first = $derived(Math.max(0, Math.floor(top / ROW) - 12))
  const last = $derived(Math.min(total ?? 0, Math.ceil((top + height) / ROW) + 12))
  $effect(() => {
    void version
    if (!total) return
    for (let p = Math.floor(first / PAGE); p <= Math.floor(Math.max(first, last - 1) / PAGE); p++) void load(p)
  })
  const rows = $derived.by(() => {
    void version
    const out: { i: number; s: Facts | undefined }[] = []
    for (let i = first; i < last; i++) out.push({ i, s: pages.get(Math.floor(i / PAGE))?.[i % PAGE] })
    return out
  })
  const order = (by: string) => (sort === by ? (desc ? 'descending' : 'ascending') : undefined)
</script>

{#snippet head(by: string, name: string)}
  {#if onsort}<button onclick={() => onsort(by)}>{name}{#if sort === by}<span class="arrow" aria-hidden="true">{desc ? '▼' : '▲'}</span>{/if}</button>{:else}{name}{/if}
{/snippet}

{#if error}
  <Loading {error} onretry={() => ((error = null), load(0))} />
{:else if total === null}
  <Loading rows={8} height="{ROW - 12}px" />
{:else if total === 0}
  {@render empty()}
{/if}
<!-- The list scrolls with the arrow keys once it has the focus. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div class={['view', { off: error || !total }]} bind:this={box} bind:clientHeight={height} onscroll={() => (top = box!.scrollTop)} tabindex="0" role="region" aria-label={label}>
  <div role="table" aria-label={label} aria-rowcount={(total ?? 0) + 1} style:min-width="{least}px" style:--cols={grid}>
    <div class="head" role="row" aria-rowindex={1}>
      <div role="columnheader" aria-sort={order('title') ?? order('artist')}>{@render head('title', 'Title')}{#if !onsort}{' · '}{/if}{@render head('artist', 'Artist')}</div>
      {#if onwant}<div role="columnheader"><span class="sr-only">Shopping list</span></div><div role="columnheader" aria-sort={reasons ? order('fit') : undefined}>{#if reasons}{@render head('fit', 'Suits my library')}{:else}In my library{/if}</div>{/if}
      {#each cols as c (c.id)}<div role="columnheader" class={{ right: c.right }} aria-sort={order(c.id)}>{@render head(c.id, c.name)}</div>{/each}
    </div>
    <div class="body" role="rowgroup" style:height="{(total ?? 0) * ROW}px">
      {#each rows as { i, s } (i)}
        <div class="row" role="row" aria-rowindex={i + 2} style:transform="translateY({i * ROW}px)">
          {#if s}
            <div class="song" role="cell"><span class="clip"><b>{s.title}</b>{#if s.mix}{' '}{s.mix}{/if}</span><span class="clip">{s.artist}</span></div>
            {#if onwant}
              <div role="cell">
                {#if s.have !== 'owned' || s.wanted}
                  {@const what = s.wanted ? 'On the shopping list. Take it off' : 'Add to the shopping list'}
                  <button class={['icon ghost', { on: s.wanted }]} aria-pressed={!!s.wanted} title={what} aria-label="{s.title}: shopping list" disabled={busy === s.id} onclick={() => want(s)}>{#if s.wanted}<ShoppingBag size={17} />{:else}<ListPlus size={17} />{/if}</button>
                {/if}
              </div>
              <div role="cell" class="mine">
                {#if judge && s.my}
                  {@const my = s.my}
                  {@const on = player.track?.id === my.id && player.playing}
                  {@const name = `${my.artist} – ${my.title}${my.mix ? ` (${my.mix})` : ''}`}
                  <button class="icon ghost" title={on ? 'Pause' : 'Listen to my copy'} aria-label="{on ? 'Pause' : 'Listen to'} my copy: {name}" onclick={() => listen(s)}><PlayIcon playing={on} size={17} /></button>
                  <div class="copy">
                    <span class="clip name" title={name}><b>{my.title}</b>{#if my.mix}{' '}{my.mix}{/if}</span>
                    <span class="clip num" title={my.artist}>{[f.duration(my.duration_s), my.bpm ? `${f.bpm(my.bpm)} BPM` : '', my.key ? showKey(my.key) : '', my.artist].filter(Boolean).join(' · ')}</span>
                  </div>
                  <button class="say" aria-pressed={s.said?.verdict === 'same'} aria-label="Same song: {s.title}" onclick={() => answer(s, my.id, 'same')}><Check size={15} /> Same song</button>
                  <button class="say" aria-pressed={s.said?.verdict === 'not'} aria-label="Not the same: {s.title}" onclick={() => answer(s, my.id, 'not')}><X size={15} /> Not the same</button>
                {:else}
                  <span class={['clip', { have: s.have === 'owned' }]} title={about(s)}>{about(s) || (s.said ? 'Not the same' : '')}</span>
                  {#if s.said && onanswer}
                    {@const said = s.said}
                    <button class="icon ghost" title="You said so. Take the answer back" aria-label="{s.title}: take my answer back" onclick={() => answer(s, said.track_id, said.verdict)}><Undo2 size={16} /></button>
                  {/if}
                {/if}
              </div>
            {/if}
            {#each cols as c (c.id)}
              <div role="cell" class={{ right: c.right, num: c.right }}>
                {#if c.id === 'key'}{#if s.key}<KeyChip code={s.key} size="sm" />{/if}
                {:else if c.id === 'energy'}{#if s.energy != null}<EnergyMeter value={s.energy} />{/if}
                {:else}<span class="clip" title={c.text!(s)}>{c.text!(s)}</span>{/if}
              </div>
            {/each}
          {:else}<div role="cell" class="wait"><span class="sr-only">Loading</span></div>{/if}
        </div>
      {/each}
    </div>
  </div>
</div>

<style>
  .view {
    flex: 1;
    min-height: 0;
    overflow: auto;
    font-size: var(--t-2);
  }
  .view:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .off {
    display: none;
  }
  .head,
  .row {
    display: grid;
    grid-template-columns: var(--cols);
    align-items: center;
  }
  .head > *,
  .row > * {
    min-width: 0;
    padding: 0 var(--s-3);
  }
  .head > :first-child,
  .row > :first-child {
    padding-left: var(--s-6);
  }
  .head {
    position: sticky;
    top: 0;
    z-index: 1;
    height: var(--control);
    background: var(--bg);
    border-bottom: 1px solid var(--border);
    color: var(--faint);
    font-weight: 500;
  }
  .head button {
    all: unset;
    line-height: var(--control);
    cursor: pointer;
  }
  .head button + button {
    margin-left: var(--s-5);
  }
  .head button:hover {
    color: var(--text);
  }
  .head button:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .arrow {
    margin-left: var(--s-2);
    font-size: var(--t-1);
    color: var(--text);
  }
  .body {
    position: relative;
  }
  .row {
    position: absolute;
    inset: 0 0 auto;
    height: var(--row);
    color: var(--muted);
  }
  .row:hover {
    background: var(--surface-2);
  }
  .row .on {
    color: var(--accent);
  }
  .mine {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .copy {
    flex: 1;
    min-width: 0;
    line-height: 1.35;
  }
  .say {
    flex: none;
    padding: 0 var(--s-3);
  }
  .say[aria-pressed='true'] {
    color: var(--accent);
    border-color: var(--accent);
  }
  :global([data-density='compact']) .copy {
    display: flex;
    gap: var(--s-4);
  }
  :global([data-density='compact']) .copy > * {
    flex: 0 1 auto;
  }
  .have {
    color: var(--ok);
  }
  .song {
    display: grid;
    line-height: 1.35;
  }
  b {
    font-size: var(--t-3);
    font-weight: 600;
    color: var(--text);
  }
  .clip {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  :global([data-density='compact']) .song {
    grid-template-columns: auto minmax(0, 1fr);
    gap: var(--s-4);
  }
  :global([data-density='compact']) b {
    font-size: var(--t-2);
  }
  .right {
    text-align: right;
  }
  .wait::before {
    content: '';
    display: block;
    width: 180px;
    height: 8px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
</style>
