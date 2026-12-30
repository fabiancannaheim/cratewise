<script lang="ts">
  // The genres over time (D-146): how the songs came, and every change since that still counts. The map flows from one
  // moment to the next; beside it stands what is different. Any moment can be made today's again, which can be undone.
  import { Pause, Play, SkipBack, SkipForward } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { day, plural, time } from '../lib/format'
  import { genreChange, genreState, type GenreTree } from '../lib/genres.svelte'
  import type { SongRow } from '../lib/genrespace/layout'
  import { href } from '../lib/router.svelte'
  import GenreSpace from './charts/GenreSpace.svelte'
  import EmptyState from './EmptyState.svelte'
  import Loading from './Loading.svelte'

  let { look, colour, onsongs, onclose }: {
    look: 'glow' | 'space' | 'islands'
    colour: (genre: number) => string
    onsongs: (ids: number[]) => void
    onclose: () => void
  } = $props()

  type Moment = { id: number; at: string | null; what: string }
  type Picture = { id: number; tree: GenreTree; songs: SongRow[]; own: number }
  let moments = $state.raw<Moment[] | null>(null)
  let error = $state<string | null>(null)
  let now = $state(0)
  let shown = $state.raw<Picture | null>(null)
  let before = $state.raw<Picture | null>(null)
  let playing = $state(false)
  let busy = $state(false)
  let flat = $state(false)
  let centre = $state<number | null>(null)
  const kept = new Map<number, Promise<Picture>>()
  const picture = (m: Moment) => {
    const known = kept.get(m.id)
    if (known) return known
    const p = api.get<Picture>(`/api/genres/moments/${m.id}`)
    kept.set(m.id, p)
    p.catch(() => kept.delete(m.id))
    return p
  }

  async function load() {
    error = null
    try {
      moments = await api.get<Moment[]>('/api/genres/moments')
      if (!moments.length) return
      await go(moments.length - 1)
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    void load()
    return () => (playing = false)
  })

  async function go(i: number) {
    if (!moments) return
    now = i
    // Pulled across many moments: only the one where it stops is worked out.
    if (!kept.has(moments[i].id)) await new Promise((r) => setTimeout(r, 150))
    if (now !== i) return
    try {
      const [p, was] = await Promise.all([picture(moments[i]), i ? picture(moments[i - 1]) : null])
      if (now !== i) return
      if (centre !== null && !p.tree.nodes.some((n) => n.id === centre && n.tracks)) centre = null
      before = was
      shown = p
      // The next one is ready when it is wanted.
      if (moments[i + 1]) void picture(moments[i + 1]).catch(() => undefined)
    } catch (e) {
      error = errorText(e)
      playing = false
    }
  }
  // As long as the map needs to flow, and a moment to look.
  const STAY = 2400
  async function run() {
    if (playing) return void (playing = false)
    playing = true
    if (now === moments!.length - 1) await go(0)
    while (playing) {
      await new Promise((r) => setTimeout(r, STAY))
      if (!playing) return
      if (now >= moments!.length - 1) return void (playing = false)
      await go(now + 1)
    }
  }
  const step = (i: number) => {
    playing = false
    void go(Math.max(0, Math.min(moments!.length - 1, i)))
  }

  const m = $derived(moments?.[now])
  const words = $derived(!m ? '' : m.at ? m.what : 'As your songs came')
  const when = $derived(m?.at ? `${day(m.at)}, ${time(m.at)}` : 'Before your first change')
  /** Under the line: both ends, and each new day that has room. */
  const dates = $derived.by(() => {
    const all = moments ?? []
    const out = [{ i: 0, text: 'Songs came' }]
    let last = ''
    all.forEach((x, i) => {
      if (!x.at) return
      const d = day(x.at)
      if (d !== last && i - out.at(-1)!.i > all.length / 5 && all.length - 1 - i > all.length / 5) out.push({ i, text: d })
      last = d
    })
    return [...out, { i: all.length - 1, text: 'Now' }]
  })
  const today = $derived(!!moments && now === moments.length - 1)
  type Line = { id: number; name: string; songs: number; note: string; size?: number }
  const nodes = $derived(new Map(shown?.tree.nodes.map((n) => [n.id, n]) ?? []))
  const line = (id: number, note = ''): Line => ({ id, name: nodes.get(id)?.name ?? '', songs: nodes.get(id)?.tracks ?? 0, note })
  /** What is different from the moment before: by the songs that lie in a genre itself, not in one below it. */
  const changed = $derived.by((): Line[] => {
    if (!shown || !before) return []
    const was = new Map(before.tree.nodes.map((n) => [n.id, n]))
    const out: (Line & { size: number })[] = []
    for (const n of shown.tree.nodes) {
      const o = was.get(n.id)
      const by = n.direct - (o?.direct ?? 0)
      if (!o) out.push({ ...line(n.id, 'new'), size: 1e6 + n.tracks })
      else if (o.name !== n.name) out.push({ ...line(n.id, `was “${o.name}”`), size: 1e6 })
      else if (by) out.push({ ...line(n.id, `${by > 0 ? '+' : '−'}${Math.abs(by).toLocaleString()}`), size: Math.abs(by) })
    }
    for (const o of before.tree.nodes) if (!nodes.has(o.id)) out.push({ id: o.id, name: o.name, songs: 0, note: 'gone', size: 1e6 + o.tracks })
    const none = shown.tree.no_genre - before.tree.no_genre
    if (none) out.push({ id: 0, name: 'No genre', songs: shown.tree.no_genre, note: `${none > 0 ? '+' : '−'}${Math.abs(none).toLocaleString()}`, size: Math.abs(none) })
    return out.sort((a, b) => b.size - a.size).slice(0, 8)
  })
  /** Where nothing can be compared, or inside an open genre: what is there. */
  const inside = $derived.by((): Line[] => {
    const ids = centre === null ? [...nodes.values()].filter((n) => !n.parents.length).map((n) => n.id) : (nodes.get(centre)?.children ?? [])
    return ids.filter((i) => nodes.get(i)?.tracks).map((i) => line(i)).sort((a, b) => b.songs - a.songs)
  })
  /** A genre that is gone today has the colour of the nearest one above it that is still there. */
  function hue(id: number): string {
    for (let i: number | undefined = id; i !== undefined; i = nodes.get(i)?.parents[0]) if (genreState.byId.has(i)) return colour(i)
    return 'var(--series-other)'
  }
  /** What the change was about; not the single songs that moved along. */
  const ringed = $derived.by(() => {
    const most = Math.max(0, ...changed.map((g) => g.size ?? 0).filter((n) => n < 1e6))
    return changed.filter((g) => g.id && nodes.has(g.id) && (g.size ?? 0) > most * 0.3).slice(0, 4).map((g) => g.id)
  })
  const marks = $derived(shown?.id === m?.id && centre === null ? ringed : [])
  /** The one under the pointer in the list. */
  let pointed = $state<number[] | null>(null)
  const used = $derived(shown?.tree.nodes.filter((n) => n.tracks).length ?? 0)

  async function back() {
    if (!m) return
    busy = true
    const ok = await genreChange(() => api.post<{ step: number }>(`/api/genres/history/${m.id}/return`, {}), 'Your genres are as they were then.')
    busy = false
    if (ok) onclose()
  }
</script>

{#snippet lines(those: Line[], heads = false)}
  {#if heads && those.length}<p class="heads muted" aria-hidden="true"><span>Songs added or gone</span><span>Now</span></p>{/if}
  <ul>
    {#each those as g (g.id)}
      <li>
        {#if g.songs}
          <button class="ghost" onclick={() => (centre = g.id)} onpointerenter={() => (pointed = [g.id])} onpointerleave={() => (pointed = null)} onfocus={() => (pointed = [g.id])} onblur={() => (pointed = null)}>
            <i style:background={hue(g.id)}></i><span class="name">{g.name}</span><span class="muted">{g.note}</span><span class="num">{g.songs.toLocaleString()}</span>
          </button>
        {:else}<span class="gone"><i></i><span class="name">{g.name}</span><span class="muted">{g.note}</span></span>{/if}
      </li>
    {:else}<li class="muted">Nothing you could see on the map.</li>{/each}
  </ul>
{/snippet}

{#if error || !moments || (moments.length && !shown)}
  <Loading {error} onretry={load} rows={8} />
{:else if !moments.length}
  <EmptyState title="Nothing has changed yet" text="Your genres are still as your songs came. Every change you make from now on becomes a moment you can go back to here.">
    <a class="button primary" href={href('games')}>Play with your genres</a>
    <button onclick={onclose}>Back to the map</button>
  </EmptyState>
{:else if shown && m}
  <div class="over">
    <div class="stage">
      <div class="canvasbox">
        {#if flat}<p class="muted flat">This computer can’t draw the map smoothly. The list shows how your genres grew.</p>
        {:else}<GenreSpace tree={shown.tree} given={shown.songs} {look} layer="shown" marks={pointed ?? marks} focus={centre} colour={hue} onfocus={(id) => (centre = id)} {onsongs} onflat={() => (flat = true)} />{/if}
      </div>
      <div class="time">
        <button class="primary" onclick={run}>{#if playing}<Pause size={18} /> Pause{:else}<Play size={18} /> Watch it grow{/if}</button>
        <button class="icon ghost" aria-label="One change back" title="One change back" disabled={!now} onclick={() => step(now - 1)}><SkipBack size={18} /></button>
        <div class="line">
        <input type="range" min="0" max={moments.length - 1} step="1" value={now} aria-label="Moment" aria-valuetext="{when}: {words}" oninput={(e) => step(e.currentTarget.valueAsNumber)} />
          <div class="ticks" aria-hidden="true">
            {#each moments as t, i (i)}<i class={{ past: i <= now }} style:left="{(100 * i) / (moments.length - 1)}%"></i>{/each}
            {#each dates as d (d.i)}<span style:left="{(100 * d.i) / (moments.length - 1)}%" class={{ start: !d.i, end: d.i === moments.length - 1 }}>{d.text}</span>{/each}
          </div>
        </div>
        <button class="icon ghost" aria-label="One change on" title="One change on" disabled={today} onclick={() => step(now + 1)}><SkipForward size={18} /></button>
        <span class="muted num">{now + 1} of {moments.length}</span>
      </div>
    </div>
    <div class="side">
      <p class="muted">{when}</p>
      <h2>{words}</h2>
      {#if shown.id !== m.id}<p class="muted" role="status">Going back…</p>{:else}
      <p class="muted">{plural(used, 'genre')} · {plural(shown.own, 'song')} placed by you · {shown.tree.no_genre.toLocaleString()} had no genre{today ? '' : ' then'}</p>
      <div class="acts">
        {#if !today}<button disabled={busy} onclick={back} title="Makes your genres what they were at this moment. What you answered about single songs stays. It can be undone.">Restore these genres</button>{/if}
        <button class="ghost" onclick={onclose}>Close</button>
      </div>
      {#if centre !== null}
        <h3>Inside {nodes.get(centre)?.name ?? 'No genre'}</h3>
        {@render lines(inside)}
        <button class="ghost" onclick={() => (centre = null)}>All genres</button>
      {:else if now}
        <h3>What changed</h3>
        {@render lines(changed, true)}
      {:else}
        <h3>Your genres then</h3>
        {@render lines(inside)}
      {/if}
      {/if}
    </div>
  </div>
{/if}

<style>
  .over {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(280px, 340px);
    gap: var(--s-7);
    align-items: start;
  }
  .stage {
    min-width: 0;
  }
  .canvasbox {
    height: min(66vh, 720px);
    min-height: 380px;
    border-radius: var(--radius-lg);
    overflow: hidden;
    box-shadow: inset 0 0 0 1px var(--border);
  }
  .flat {
    padding: var(--s-7);
  }
  .time {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-top: var(--s-5);
  }
  .line {
    position: relative;
    flex: 1;
    min-width: 0;
    padding-bottom: var(--s-7);
  }
  .line input {
    display: block;
    width: 100%;
    margin: 0;
    accent-color: var(--accent);
  }
  .line input:focus {
    box-shadow: none;
    border: 0;
    outline: none;
  }
  .line input:focus-visible::-webkit-slider-thumb {
    outline: 2px solid var(--text);
    outline-offset: 2px;
  }
  .line input:focus-visible::-moz-range-thumb {
    outline: 2px solid var(--text);
    outline-offset: 2px;
  }
  .ticks {
    position: absolute;
    inset: auto var(--s-4) 0;
    height: var(--s-7);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .ticks i {
    position: absolute;
    top: 0;
    width: 2px;
    height: var(--s-3);
    background: var(--border-strong);
  }
  .ticks i.past {
    background: var(--accent);
  }
  .ticks span {
    position: absolute;
    bottom: 0;
    transform: translateX(-50%);
    white-space: nowrap;
  }
  .ticks .start {
    transform: none;
  }
  .ticks .end {
    transform: translateX(-100%);
  }
  .heads {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-4);
    margin: 0;
    font-size: var(--t-2);
  }
  h2 {
    margin: var(--s-2) 0 var(--s-3);
    font-size: var(--t-5);
    overflow-wrap: anywhere;
  }
  .acts {
    display: flex;
    gap: var(--s-4);
    margin: var(--s-5) 0;
  }
  ul {
    display: grid;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li button,
  .gone {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    width: 100%;
    min-height: var(--control);
    padding: 0;
    font-size: var(--t-3);
    font-weight: 400;
    color: var(--text);
  }
  li i {
    flex: none;
    width: var(--s-4);
    height: var(--s-4);
    border-radius: var(--r-full);
    background: var(--series-other);
  }
  .name {
    flex: 1;
    min-width: 0;
    text-align: left;
    overflow-wrap: anywhere;
  }
  h3 {
    margin: var(--s-6) 0 var(--s-3);
    font-size: var(--t-3);
  }
</style>
