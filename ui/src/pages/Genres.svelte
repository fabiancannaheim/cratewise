<script lang="ts">
  // Genres (M15, PLAN_GENRES.md 7): the genre map, the editable tree, the names still to
  // map, and one page per genre (?g=id).
  import { onMount } from 'svelte'
  import { Library } from '@lucide/svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import ChartCard from '../components/charts/ChartCard.svelte'
  import Sunburst from '../components/charts/Sunburst.svelte'
  import GenreOutline from '../components/GenreOutline.svelte'
  import GenreUnmapped from '../components/GenreUnmapped.svelte'
  import GenrePage from '../components/GenrePage.svelte'
  import { api } from '../lib/api'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { genreState, loadGenres, pathOf, type GenreNode } from '../lib/genres.svelte'
  import { href, navigate, replaceParams, route } from '../lib/router.svelte'
  import { pct } from '../lib/charts'

  const TABS = [
    { id: 'map', label: 'Map' },
    { id: 'tree', label: 'Edit tree' },
    { id: 'unmapped', label: 'Unmapped' },
  ] as const

  let unmappedCount = $state<number | null>(null)
  let selected = $state<number | null>(null)

  const params = $derived(route.params)
  const genreId = $derived(params.has('g') ? Number(params.get('g')) : null)
  const tab = $derived((params.get('tab') as (typeof TABS)[number]['id'] | null) ?? 'map')
  const centre = $derived(params.has('c') ? Number(params.get('c')) : null)
  const tree = $derived(genreState.tree)

  async function counts() {
    try {
      unmappedCount = (await api.get<unknown[]>('/api/genres/unmapped')).length
    } catch {
      unmappedCount = null
    }
  }

  onMount(() => {
    loadGenres(true)
    counts()
    return whenJobFinishes(() => {
      loadGenres(true)
      counts()
    })
  })

  function setTab(id: string) {
    const p = new URLSearchParams()
    if (id !== 'map') p.set('tab', id)
    navigate('genres', p)
  }

  function zoom(id: number | null) {
    const p = new URLSearchParams(params)
    if (id === null) p.delete('c')
    else p.set('c', String(id))
    replaceParams(p)
    selected = id
  }

  const sel = $derived(selected !== null ? genreState.byId.get(selected) : centre !== null ? genreState.byId.get(centre) : undefined)

  // The table view of the map: the tree as indented rows, each genre once per place.
  const rows = $derived.by(() => {
    if (!tree) return []
    const out: (string | number)[][] = []
    const walk = (n: GenreNode, depth: number) => {
      if (!n.tracks || depth > 6) return
      out.push([`${'  '.repeat(depth)}${n.name}`, n.tracks, n.direct, pct(n.tracks, tree.total)])
      n.children
        .map((c) => genreState.byId.get(c))
        .filter((c): c is GenreNode => !!c)
        .sort((a, b) => b.tracks - a.tracks)
        .forEach((c) => walk(c, depth + 1))
    }
    const top = centre !== null ? [genreState.byId.get(centre)].filter((n): n is GenreNode => !!n) : tree.nodes.filter((n) => !n.parents.length)
    top.sort((a, b) => b.tracks - a.tracks).forEach((n) => walk(n, 0))
    if (centre === null) out.push(['No genre', tree.no_genre, tree.no_genre, pct(tree.no_genre, tree.total)])
    return out
  })

  const crumbs = $derived(centre !== null ? pathOf(centre, genreState.byId) : [])
</script>

<div class="page">
  {#if genreId !== null}
    <GenrePage id={genreId} onedit={() => navigate('genres', { tab: 'tree' })} />
  {:else}
    <PageHeader title="Genres" subtitle="Your own genre tree. Tags, and later Discogs, MusicBrainz and the sound model, are translated into it; your choices always win." />
    <div class="tabs" role="tablist" aria-label="Genre views">
      {#each TABS as t (t.id)}
        <button role="tab" aria-selected={tab === t.id} class={{ active: tab === t.id }} onclick={() => setTab(t.id)}>
          {t.label}{#if t.id === 'unmapped' && unmappedCount}{' '}<span class="count">{unmappedCount}</span>{/if}
        </button>
      {/each}
    </div>

    {#if !tree}
      <p class="muted">Loading…</p>
    {:else if tab === 'map'}
      <ChartCard
        title="Genre map"
        subtitle="Rings are the levels of your tree; arc size is tracks in or below. Click to zoom in, the centre to go back up. Hatched: tracks with no more specific genre."
        head={['Genre', 'Tracks in or below', 'Directly', 'Share']}
        {rows}
        wide
      >
        <div class="mapwrap">
          <div>
            {#if crumbs.length}
              <nav class="crumbs small" aria-label="Zoomed into">
                <button class="link" onclick={() => zoom(null)}>Library</button>
                {#each crumbs as c (c.id)} › <button class="link" onclick={() => zoom(c.id)}>{c.name}</button>{/each}
              </nav>
            {/if}
            <Sunburst {tree} {centre} onzoom={zoom} onselect={(id) => (selected = id)} {selected} />
          </div>
          <aside class="info">
            {#if sel}
              <h3>{sel.name}</h3>
              <p class="muted small">{pathOf(sel.id, genreState.byId).slice(0, -1).map((n) => n.name).join(' › ') || 'Top level'}</p>
              <p><strong>{sel.tracks.toLocaleString()}</strong> tracks in or below · {sel.direct.toLocaleString()} directly</p>
              {#if sel.parents.length > 1}<p class="small muted">Also under {sel.parents.map((p) => genreState.byId.get(p)?.name).join(' and ')}</p>{/if}
              {#if sel.aliases.length}<p class="small muted">Also called {sel.aliases.join(', ')}</p>{/if}
              <div class="btns">
                <a class="button primary" href={href('genres', { g: sel.id })}>Open genre page</a>
                <a class="button" href={href('library', { genre: sel.id })}><Library size={14} /> Tracks</a>
              </div>
            {:else}
              <h3>{tree.total.toLocaleString()} tracks</h3>
              <p class="muted small">
                {(tree.total - tree.no_genre).toLocaleString()} with a genre · {tree.no_genre.toLocaleString()} without (grey).
                Hover or focus a genre for details; Tab into the map and use the arrow keys.
              </p>
              {#if unmappedCount}
                <p class="small"><button class="link" onclick={() => setTab('unmapped')}>{unmappedCount} tag name{unmappedCount === 1 ? '' : 's'} not mapped yet</button></p>
              {/if}
            {/if}
          </aside>
        </div>
      </ChartCard>
    {:else if tab === 'tree'}
      <section class="card pad"><GenreOutline {tree} /></section>
    {:else}
      <GenreUnmapped onchanged={counts} />
    {/if}
  {/if}
</div>

<style>
  .tabs {
    display: flex;
    gap: 0.25rem;
    margin-bottom: 0.9rem;
    border-bottom: 1px solid var(--border);
  }
  .tabs button {
    background: none;
    border: 0;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 0.5rem 0.8rem;
    color: var(--muted);
  }
  .tabs button.active {
    color: var(--text);
    border-bottom-color: var(--accent);
  }
  .count {
    font-size: 0.72rem;
    padding: 0 0.4rem;
    border-radius: 999px;
    background: color-mix(in srgb, var(--warn) 16%, transparent);
    color: var(--warn);
  }
  .mapwrap {
    display: grid;
    grid-template-columns: minmax(280px, 560px) minmax(220px, 1fr);
    gap: 1.5rem;
    align-items: start;
  }
  @media (max-width: 900px) {
    .mapwrap {
      grid-template-columns: 1fr;
    }
  }
  .info h3 {
    margin: 0.2rem 0;
  }
  .info p {
    margin: 0.3rem 0;
  }
  .btns {
    display: flex;
    gap: 0.5rem;
    margin-top: 0.6rem;
    flex-wrap: wrap;
  }
  .crumbs {
    margin-bottom: 0.4rem;
  }
  .pad {
    padding: 1rem;
  }
  .small {
    font-size: 0.8rem;
  }
</style>
