<script lang="ts">
  // One genre (PLAN_GENRES.md 7.3): where it sits, its other names, where its tracks
  // come from, the genres below it, small charts and its tracks.
  import Loading from './Loading.svelte'
  import { Library, Pencil, Play } from '@lucide/svelte'
  import { api, errorText, type Counted, type Track, type TrackPage } from '../lib/api'
  import { genreState, loadGenres, SOURCE_NAMES, type GenreDetail } from '../lib/genres.svelte'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import ChartCard from './charts/ChartCard.svelte'
  import RangeBars from './charts/RangeBars.svelte'
  import RankedBars from './charts/RankedBars.svelte'
  import KeyWheel from './KeyWheel.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import KeyChip from './KeyChip.svelte'
  import { duration } from '../lib/format'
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

  let detail = $state<GenreDetail | null>(null)
  let stats = $state<Stats | null>(null)
  let tracks = $state<Track[]>([])
  let total = $state(0)
  let only = $state(false)
  let error = $state<string | null>(null)

  async function load(gid: number, onlyThis: boolean) {
    error = null
    try {
      const q = onlyThis ? { genre_only: gid } : { genre: gid }
      const [d, s, page] = await Promise.all([
        api.get<GenreDetail>(`/api/genres/${gid}`),
        api.get<Stats>(`/api/genres/${gid}/stats`, { only: onlyThis }),
        api.get<TrackPage>('/api/tracks', { ...q, limit: 200, sort: 'artist' }),
        loadGenres(),
      ])
      if (gid !== id) return
      detail = d
      stats = s
      tracks = page.items
      total = page.total
    } catch (e) {
      error = errorText(e)
    }
  }

  $effect(() => {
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

  function openLibrary() {
    navigate('library', only ? { genre_only: String(id) } : { genre: String(id) })
  }
</script>

{#if error}
  <Loading {error} onretry={() => load(id, only)} />
{:else if detail && node}
  <header class="head">
    <nav class="paths small" aria-label="Where this genre sits">
      {#each detail.paths as p, i (i)}
        <div>
          <a href={href('genres')}>Genres</a>
          {#each p.slice(0, -1) as name (name)}
            › {@render crumb(name)}
          {/each}
        </div>
      {/each}
    </nav>
    <h1>{detail.name}</h1>
    {#if detail.aliases.length}<p class="muted small">Also called: {detail.aliases.join(', ')}</p>{/if}
    {#if detail.description}<p>{detail.description}</p>{/if}
    <p class="counts">
      <strong>{node.tracks.toLocaleString()}</strong> tracks{#if node.direct !== node.tracks}, {node.direct.toLocaleString()} of them directly here{/if}
      {#if node.bpm_hint}<span class="muted"> · typical tempo {node.bpm_hint[0]}–{node.bpm_hint[1]} BPM</span>{/if}
    </p>
    {#if sourceTotal && Object.keys(detail.sources).length > 1}
      <div class="mix" role="img" aria-label={`Where the genre comes from: ${Object.entries(detail.sources).map(([s, n]) => `${SOURCE_NAMES[s] ?? s} ${n}`).join(', ')}`}>
        {#each Object.entries(detail.sources) as [s, n], i (s)}
          <span class="part" style:flex={n} style:background={`var(--series-${(i % 8) + 1})`}></span>
        {/each}
      </div>
      <p class="small muted legend">
        {#each Object.entries(detail.sources) as [s, n], i (s)}<span><span class="dot" style:background={`var(--series-${(i % 8) + 1})`}></span>{SOURCE_NAMES[s] ?? s} {n.toLocaleString()}</span>{/each}
      </p>
    {/if}
    <div class="buttons">
      <button class="primary" onclick={openLibrary}><Library size={15} /> Open in library</button>
      <button disabled={!tracks.length} onclick={() => tracks[0] && play(tracks[0] as unknown as Playing, { list })}><Play size={15} /> Play all</button>
      {#if onedit}<button onclick={onedit}><Pencil size={14} /> Edit in the tree</button>{/if}
      <label class="only"><input type="checkbox" bind:checked={only} /> Only this genre (not the ones below)</label>
    </div>
    {#if children.length}
      <div class="kids">
        {#each children as c (c!.id)}
          <a class={['kid', { none: !c!.tracks }]} href={href('genres', { g: c!.id })}>{c!.name} <span class="faint">{c!.tracks}</span></a>
        {/each}
      </div>
    {/if}
    {#if detail.mapped_from.length}
      <p class="faint small">Tag names mapped here: {detail.mapped_from.map((m) => m.raw_example).join(', ')}</p>
    {/if}
  </header>

  {#if stats && stats.tracks}
    <div class="charts">
      <ChartCard title="Tempo" subtitle="Tracks per BPM" rows={stats.bpm.map((b) => [b.value, b.n])} head={['BPM', 'Tracks']}>
        <RangeBars data={bins(stats.bpm, stats.bpm)} label="Tempo" name={(x) => `${x} BPM`} color={() => 'var(--wave-low)'} mirror height={190} onselect={(r) => r && navigate('library', { genre: String(id), bpm_min: String(r[0] - 0.5), bpm_max: String(r[1] + 0.49) })} />
      </ChartCard>
      <ChartCard title="Keys" subtitle="Click a key to see those tracks" rows={stats.keys.map((k) => [k.value, k.n])} head={['Key', 'Tracks']}>
        <div class="wheel"><KeyWheel counts={keyCounts} size={230} onpick={(code) => navigate('library', { genre: String(id), key: code })} /></div>
      </ChartCard>
      <ChartCard title="Top artists" rows={stats.artists.map((a) => [a.value, a.n])} head={['Artist', 'Tracks']}>
        <RankedBars data={stats.artists} total={stats.tracks} link={(v) => href('library', { genre: id, q: v })} />
      </ChartCard>
      <ChartCard title="Top labels" rows={stats.labels.map((a) => [a.value, a.n])} head={['Label', 'Tracks']}>
        <RankedBars data={stats.labels} total={stats.tracks} link={(v) => href('library', { genre: id, label: v })} />
      </ChartCard>
    </div>
  {/if}

  <section class="card list">
    <h2>Tracks <span class="muted small">{total.toLocaleString()}{total > tracks.length ? `, first ${tracks.length} shown` : ''}</span></h2>
    <table class="plain">
      <thead class="sr-only"><tr><th>Play</th><th>Track</th><th>Genres</th><th>BPM</th><th>Key</th><th>Length</th></tr></thead>
      <tbody>
        {#each tracks as t (t.id)}
          <tr>
            <td class="p"><button class="icon" aria-label={`Play ${t.title}`} onclick={() => play(t as unknown as Playing, { list })}><PlayIcon playing={player.track?.id === t.id && player.playing} size={12} /></button></td>
            <td><a href={href('library', { track: t.id })}><strong>{t.title ?? t.filename}</strong>{#if t.mix}{' '}<span class="muted">{t.mix}</span>{/if}</a><div class="muted small">{t.artist ?? ''}</div></td>
            <td class="small muted">{t.genre_names ?? ''}</td>
            <td class="num">{t.bpm ? Math.round(t.bpm * 10) / 10 : ''}</td>
            <td>{#if t.key_camelot}<KeyChip code={t.key_camelot} size="sm" />{/if}</td>
            <td class="num muted">{duration(t.duration_s)}</td>
          </tr>
        {:else}
          <tr><td class="muted" colspan="6">No tracks{only ? ' directly in this genre' : ''} yet.</td></tr>
        {/each}
      </tbody>
    </table>
  </section>
{:else}
  <Loading />
{/if}

{#snippet crumb(name: string)}
  {#if idOf(name) !== undefined}<a href={href('genres', { g: idOf(name)! })}>{name}</a>{:else}{name}{/if}
{/snippet}

<style>
  .head {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    margin-bottom: var(--s-5);
  }
  h1 {
    margin: 0;
    font-size: var(--t-5);
  }
  .paths a {
    color: var(--muted);
  }
  p {
    margin: 0;
  }
  .mix {
    display: flex;
    gap: var(--s-1);
    height: 8px;
    max-width: 30rem;
  }
  .part {
    border-radius: var(--radius-sm);
  }
  .legend {
    display: flex;
    gap: var(--s-5);
    flex-wrap: wrap;
  }
  .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-right: var(--s-2);
  }
  .buttons {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
    margin-top: var(--s-2);
  }
  .only {
    display: inline-flex;
    gap: var(--s-2);
    align-items: center;
    margin-left: var(--s-3);
  }
  .kids {
    display: flex;
    gap: var(--s-3);
    flex-wrap: wrap;
  }
  .kid {
    padding: var(--s-1) var(--s-4);
    border-radius: var(--r-full);
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text);
    text-decoration: none;
    font-size: var(--t-2);
  }
  .none {
    color: var(--faint);
    background: none;
  }
  .kid:hover {
    background: var(--surface-3);
  }
  .charts {
    display: grid;
    grid-template-columns: repeat(2, minmax(320px, 1fr));
    gap: var(--s-5);
    margin-bottom: var(--s-5);
  }
  .wheel {
    display: grid;
    place-items: center;
  }
  .list {
    padding: var(--s-5);
  }
  .list h2 {
    margin: 0 0 var(--s-3);
    font-size: var(--t-3);
  }
  table {
    width: 100%;
  }
  td {
    padding: var(--s-2) var(--s-3);
    vertical-align: middle;
  }
  td a {
    color: var(--text);
    text-decoration: none;
  }
  .p {
    width: 2rem;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
</style>
