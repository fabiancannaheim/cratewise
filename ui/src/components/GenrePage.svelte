<script lang="ts">
  // One genre (PLAN_GENRES.md 7.3), like a record sleeve: its covers, a play button, the
  // genres inside it, its songs, and beside them how it sounds. Names and sources are folded.
  import Loading from './Loading.svelte'
  import { ChevronRight, Library, Pencil, Play, Shapes, X } from '@lucide/svelte'
  import { api, errorText, type Counted, type Track, type TrackPage } from '../lib/api'
  import { familySlots, genreChange, genreState, loadGenres, seriesColor, slotOf, SOURCE_NAMES, type GenreDetail } from '../lib/genres.svelte'
  import { fromList, play, type Playing } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import GenreAddress from './GenreAddress.svelte'
  import GenrePicker from './GenrePicker.svelte'
  import ChartCard from './charts/ChartCard.svelte'
  import RangeBars from './charts/RangeBars.svelte'
  import RankedBars from './charts/RankedBars.svelte'
  import KeyWheel from './KeyWheel.svelte'
  import Mosaic from './Mosaic.svelte'
  import SomethingOff from './SomethingOff.svelte'
  import SongRows from './SongRows.svelte'
  import { bins } from '../lib/facets.svelte'

  let { id, onedit }: { id: number; onedit?: () => void } = $props()

  type Stats = {
    tracks: number
    bpm: Counted<number>[]
    keys: Counted[]
    years: Counted<number>[]
    artists: Counted[]
    labels: Counted[]
  }

  const PAGE = 100
  let detail = $state<GenreDetail | null>(null)
  let stats = $state<Stats | null>(null)
  let tracks = $state<Track[]>([])
  let total = $state(0)
  let only = $state(false)
  let error = $state<string | null>(null)

  async function load(gid: number, onlyThis: boolean) {
    const late = () => gid !== id || onlyThis !== only
    error = null
    try {
      const q = onlyThis ? { genre_only: gid } : { genre: gid }
      const [d, s, page] = await Promise.all([
        api.get<GenreDetail>(`/api/genres/${gid}`),
        api.get<Stats>(`/api/genres/${gid}/stats`, { only: onlyThis }),
        api.get<TrackPage>('/api/tracks', { ...q, limit: PAGE, sort: 'artist' }),
        loadGenres(),
      ])
      if (late()) return
      detail = d
      stats = s
      tracks = page.items
      total = page.total
    } catch (e) {
      if (!late()) error = errorText(e)
    }
  }

  $effect(() => {
    void genreState.version // an Undo changes it from outside
    load(id, only)
  })

  const node = $derived(genreState.byId.get(id))
  const children = $derived(
    (node?.children ?? [])
      .map((c) => genreState.byId.get(c))
      .filter((c) => !!c)
      .sort((a, b) => b!.tracks - a!.tracks),
  )
  const keyCounts = $derived(stats ? Object.fromEntries(stats.keys.map((k) => [k.value, k.n])) : null)
  const list = $derived(fromList(tracks as unknown as Playing[]))
  const sourceTotal = $derived(detail ? Object.values(detail.sources).reduce((a, b) => a + b, 0) : 0)

  const idOf = (name: string) => genreState.tree?.nodes.find((n) => n.name === name)?.id

  const inLibrary = $derived(href('library', only ? { genre_only: id } : { genre: id }))

  const covers = $derived(tracks.filter((t) => t.has_artwork).slice(0, 4).map((t) => t.id))
  const slots = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const colour = (g: number) => {
    const s = slotOf(g, slots, genreState.byId)
    return s < 0 ? 'var(--series-other)' : seriesColor(s)
  }
  const filled = $derived(children.filter((c) => c!.tracks))
  const empty = $derived(children.filter((c) => !c!.tracks))
  let allKids = $state(false)
  const songs = (n: number) => `${n.toLocaleString()} song${n === 1 ? '' : 's'}`

  // Where it comes from, as Wikidata tells it (D-121). Only a fact to read.
  const SHORT: Record<string, string> = { 'United Kingdom': 'the UK', 'United States': 'the US', Netherlands: 'the Netherlands' }
  const and = (xs: string[]) => (xs.length > 1 ? `${xs.slice(0, -1).join(', ')} and ${xs.at(-1)}` : xs[0])
  const story = $derived.by(() => {
    const r = detail?.reference
    if (!r) return ''
    const where = r.country.length ? ` in ${and(r.country.map((c) => SHORT[c] ?? c))}` : ''
    const born = r.since ? `Started around ${r.since}${where}.` : where ? `Started${where}.` : ''
    return [born, r.from.length ? `Grew out of ${and(r.from)}.` : ''].filter(Boolean).join(' ')
  })

  // Notes about other genres: they never give a song a genre.
  const LINKS = [
    { kind: 'confused', way: 'both', label: 'Often confused with', add: 'Add one that is easy to mix up…' },
    { kind: 'influenced', way: 'from', label: 'Comes from', add: 'Add one it comes from…' },
  ] as const
  const link = (kind: string, g: { id: number; name: string }) =>
    genreChange(() => api.put(`/api/genres/${id}/links`, { other: g.id, kind }), `Noted: ${detail?.name} ${kind === 'confused' ? 'is often confused with' : 'comes from'} ${g.name}.`)
  const unlink = (kind: string, g: { id: number; name: string }) =>
    genreChange(() => api.del(`/api/genres/${id}/links/${g.id}?kind=${kind}`), `${g.name} is no longer noted here.`)

  async function more() {
    const before = tracks
    const q = only ? { genre_only: id } : { genre: id }
    try {
      const page = await api.get<TrackPage>('/api/tracks', { ...q, limit: PAGE, sort: 'artist', offset: tracks.length })
      if (tracks === before) tracks = [...tracks, ...page.items]
    } catch (e) {
      error = errorText(e)
    }
  }
</script>

{#if error}
  <Loading {error} onretry={() => load(id, only)} />
{:else if detail && node}
  <header class="head" style:--hue={colour(id)}>
    {#if covers.length}<div class="cover"><Mosaic ids={covers} size={176} radius="var(--radius-lg)" /></div>
    {:else}<div class="cover blank"><Shapes size={52} strokeWidth={1.5} /></div>{/if}
    <div class="text">
      <nav aria-label="Where this genre sits">
        {#each detail.paths as p, i (i)}
          <div>
            <a href={href('genres')}>Genres</a>
            {#each p.slice(0, -1) as name (name)}<ChevronRight size={14} />{@render crumb(name)}{/each}
          </div>
        {/each}
      </nav>
      <h1>{detail.name}</h1>
      <p class="muted facts">
        {songs(node.tracks)}{#if node.bpm_hint}{' '}· usually {node.bpm_hint[0]}–{node.bpm_hint[1]} BPM{/if}
      </p>
      {#if story}<p class="muted facts">{story} <a href={detail.reference!.url} target="_blank" rel="noreferrer">Wikidata</a></p>{/if}
      <div class="buttons">
        <button class="primary big" disabled={!tracks.length} onclick={() => tracks[0] && play(tracks[0] as unknown as Playing, { list })}><Play size={18} /> Play</button>
        <a class="button big" href={inLibrary}><Library size={16} /> Open in the library</a>
        {#if onedit}<button class="ghost big" onclick={onedit}><Pencil size={15} /> Edit</button>{/if}
        {#key id}<SomethingOff big genres={[{ id, name: detail.name }]} {onedit} />{/key}
      </div>
    </div>
  </header>

  {#if children.length}
    <section class="kids" aria-label="Genres inside {detail.name}">
      {#each filled as c (c!.id)}
        <a class="kid" href={href('genres', { g: c!.id })}>
          <span class="name">{c!.name}</span><span class="muted n">{c!.tracks.toLocaleString()}</span>
          <i style:width="{(100 * c!.tracks) / Math.max(1, filled[0]!.tracks)}%" style:background={colour(c!.id)}></i>
        </a>
      {/each}
      {#if allKids}{#each empty as c (c!.id)}<a class="kid none" href={href('genres', { g: c!.id })}><span class="name">{c!.name}</span><span class="n">0</span></a>{/each}
      {:else if empty.length}<button class="ghost" onclick={() => (allKids = true)}>{empty.length} more without songs</button>{/if}
    </section>
  {/if}

  <div class="both">
    <section class="songs">
      <div class="listhead">
        <h2>Songs</h2>
        {#if node.direct !== node.tracks}
          <div class="seg" role="group" aria-label="Which songs">
            <button aria-pressed={!only} onclick={() => (only = false)}>All {node.tracks.toLocaleString()}</button>
            <button aria-pressed={only} onclick={() => (only = true)}>Only {detail.name} itself {node.direct.toLocaleString()}</button>
          </div>
        {/if}
      </div>
      {#if tracks.length}
        <SongRows songs={tracks} label="Songs" note={(t) => (t.genre_names ?? '').split(', ').filter((n) => n !== detail?.name).join(', ')} />
        {#if total > tracks.length}<button class="more" onclick={more}>Show more ({(total - tracks.length).toLocaleString()} left)</button>{/if}
      {:else}
        <p class="muted">No songs {only ? 'directly in this genre' : 'here'} yet. Accept suggestions on <a href={href('review', { kind: 'genre' })}>Your ear</a>.</p>
      {/if}
    </section>

    {#if stats && stats.tracks}
      <aside aria-label="How {detail.name} sounds">
        <!-- A question to me goes first; answered, it is one of the notes. -->
        {#if !detail.address.by}{@render place()}{/if}
        <ChartCard title="Tempo" rows={stats.bpm.map((b) => [b.value, b.n])} head={['BPM', 'Songs']}>
          <RangeBars data={bins(stats.bpm, stats.bpm)} label="Tempo" name={(x) => `${x} BPM`} color={() => 'var(--wave-low)'} mirror height={120} onselect={(r) => r && navigate('library', { genre: String(id), bpm_min: String(r[0] - 0.5), bpm_max: String(r[1] + 0.49) })} />
        </ChartCard>
        <ChartCard title="Keys" rows={stats.keys.map((k) => [k.value, k.n])} head={['Key', 'Songs']}>
          <div class="wheel"><KeyWheel counts={keyCounts} size={230} onpick={(code) => navigate('library', { genre: String(id), key: code })} /></div>
        </ChartCard>
        {#if stats.artists.length}
          <ChartCard title="Artists" rows={stats.artists.map((a) => [a.value, a.n])} head={['Artist', 'Songs']}>
            <RankedBars data={stats.artists.slice(0, 6)} total={stats.tracks} link={(v) => href('library', { genre: id, q: v })} />
          </ChartCard>
        {/if}
        {#if stats.labels.length}
          <ChartCard title="Labels" rows={stats.labels.map((a) => [a.value, a.n])} head={['Label', 'Songs']}>
            <RankedBars data={stats.labels.slice(0, 6)} total={stats.tracks} link={(v) => href('library', { genre: id, label: v })} />
          </ChartCard>
        {/if}
        {#if detail.address.by}{@render place()}{/if}
        <section class="links" aria-label="Notes about other genres">
          {#each LINKS as l (l.kind)}
            {@const those = detail.links.filter((x) => x.kind === l.kind && x.way === l.way)}
            <h3>{l.label}</h3>
            {#if those.length}
              <ul>
                {#each those as x (x.id)}
                  <li>
                    <a href={href('genres', { g: x.id })}>{x.name}</a>{#if x.note}<span class="muted">{x.note}</span>{/if}
                    <button class="icon" aria-label={`Remove ${x.name} from “${l.label}”`} title="Remove" onclick={() => unlink(l.kind, x)}><X size={14} /></button>
                  </li>
                {/each}
              </ul>
            {/if}
            <GenrePicker label={l.label} placeholder={l.add} exclude={[id, ...those.map((x) => x.id)]} onpick={(g) => link(l.kind, g)} />
          {/each}
          {#if detail.links.some((x) => x.way === 'to')}
            <h3>Led to</h3>
            <p>{#each detail.links.filter((x) => x.way === 'to') as x, i (x.id)}{i ? ', ' : ''}<a href={href('genres', { g: x.id })}>{x.name}</a>{/each}</p>
          {/if}
        </section>
        {#if detail.description || detail.aliases.length || sourceTotal || detail.mapped_from.length}
          <details>
            <summary>About this genre</summary>
            {#if detail.description}<p>{detail.description}</p>{/if}
            <dl>
              {#if detail.aliases.length}<dt>Also called</dt><dd>{detail.aliases.join(', ')}</dd>{/if}
              {#if detail.mapped_from.length}<dt>Names in your files that mean it</dt><dd>{detail.mapped_from.map((m) => m.raw_example).join(', ')}</dd>{/if}
              {#if sourceTotal}<dt>Who says so</dt><dd>{#each Object.entries(detail.sources) as [src, n] (src)}<div>{SOURCE_NAMES[src] ?? src}: {songs(n)}</div>{/each}</dd>{/if}
            </dl>
          </details>
        {/if}
      </aside>
    {/if}
  </div>
{:else}
  <Loading />
{/if}

{#snippet place()}<GenreAddress {id} name={detail!.name} address={detail!.address} />{/snippet}

{#snippet crumb(name: string)}
  {#if idOf(name) !== undefined}<a href={href('genres', { g: idOf(name)! })}>{name}</a>{:else}{name}{/if}
{/snippet}

<style>
  .links h3 {
    margin: var(--s-5) 0 var(--s-3);
    font-size: var(--t-3);
  }
  .links ul {
    list-style: none;
    margin: 0 0 var(--s-3);
    padding: 0;
  }
  .links li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .links li .icon {
    margin-left: auto;
  }
  .head {
    display: flex;
    align-items: flex-end;
    gap: var(--s-7);
    margin-bottom: var(--s-7);
  }
  .cover {
    flex: none;
    width: 176px;
    height: 176px;
    border-radius: var(--radius-lg);
    border-bottom: 4px solid var(--hue);
    overflow: hidden;
    box-shadow: var(--shadow);
  }
  .blank {
    display: grid;
    place-items: center;
    color: var(--faint);
    background: var(--surface-2);
    box-shadow: none;
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  nav div {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    color: var(--muted);
    font-size: var(--t-2);
  }
  nav a {
    color: var(--muted);
  }
  h1 {
    margin: var(--s-2) 0 0;
    font-size: var(--t-6);
    line-height: 1.15;
    overflow-wrap: anywhere;
  }
  .facts {
    margin: var(--s-3) 0 0;
  }
  .buttons {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-6);
  }
  .kids {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: var(--s-3) var(--s-6);
    margin-bottom: var(--s-7);
  }
  .kid {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4);
    min-height: calc(var(--control) + 6px);
    padding-bottom: var(--s-3);
    color: var(--text);
    text-decoration: none;
  }
  .kid .name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .kid:hover .name {
    text-decoration: underline;
  }
  .kid i {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 4px;
    border-radius: var(--radius-sm);
  }
  .none,
  .none .n {
    color: var(--muted);
  }
  .kids button {
    justify-self: start;
    padding-left: 0;
  }
  .n {
    font-variant-numeric: tabular-nums;
  }
  .both {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 320px;
    gap: var(--s-8);
    align-items: start;
  }
  @media (max-width: 1000px) {
    .both {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .listhead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-5);
    min-height: var(--control);
    margin-bottom: var(--s-4);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  .more {
    margin-top: var(--s-5);
  }
  aside {
    display: grid;
    gap: var(--s-7);
  }
  aside :global(.chart) {
    padding: 0;
    gap: var(--s-3);
    border: 0;
    background: none;
    box-shadow: none;
  }
  aside :global(.ranked a) {
    grid-template-columns: minmax(0, 9rem) 1fr 2rem;
    padding: var(--s-2) 0;
  }
  .wheel {
    display: grid;
    place-items: center;
  }
  summary {
    min-height: var(--control);
    align-content: center;
    font-weight: 600;
    cursor: pointer;
  }
  dl {
    margin: 0;
  }
  dt {
    margin-top: var(--s-4);
    color: var(--muted);
    font-size: var(--t-2);
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
</style>
