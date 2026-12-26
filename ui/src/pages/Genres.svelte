<script lang="ts">
  // Genres (M15, PLAN_GENRES.md 7): the genre map, the editable tree, the names still to
  // map, and one page per genre (?g=id).
  import { onMount } from 'svelte'
  import { ChevronLeft, CircleDot, Orbit } from '@lucide/svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import ChartCard from '../components/charts/ChartCard.svelte'
  import Sunburst from '../components/charts/Sunburst.svelte'
  import GenreUniverse, { type Star, type Universe } from '../components/charts/GenreUniverse.svelte'
  import GenreExplorePanel from '../components/GenreExplorePanel.svelte'
  import { fromList, play, type Playing } from '../lib/player.svelte'
  import GenreOutline from '../components/GenreOutline.svelte'
  import GenreUnmapped from '../components/GenreUnmapped.svelte'
  import GenrePage from '../components/GenrePage.svelte'
  import { api } from '../lib/api'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { familySlots, genreState, loadGenres, pathOf, seriesColor, slotOf, type GenreNode } from '../lib/genres.svelte'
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

  // The universe's stars: every song with its genre (one request, compact rows).
  type Row = [number, number, number | null, number | null, string | null, string, string, string, number | null, boolean]
  let universe = $state<Universe | null>(null)
  async function loadUniverse() {
    try {
      const r = await api.get<{ tracks: Row[]; total: number; sampled: boolean }>('/api/genre-universe')
      universe = {
        total: r.total,
        sampled: r.sampled,
        stars: r.tracks.map(([id, genre, energy, bpm, key, artist, title, mix, dur, art]) => ({
          id, genre, energy, bpm, key, artist, title, mix, duration: dur, art,
        })),
      }
    } catch {
      universe = null
    }
  }

  onMount(() => {
    loadGenres(true)
    counts()
    loadUniverse()
    const onEdit = () => loadUniverse()
    window.addEventListener('cratewise:values-edited', onEdit)
    const stop = whenJobFinishes(() => {
      loadGenres(true)
      counts()
      loadUniverse()
    })
    return () => {
      window.removeEventListener('cratewise:values-edited', onEdit)
      stop()
    }
  })

  const view = $derived(params.get('view') === 'rings' ? 'rings' : 'universe')
  function setView(v: 'universe' | 'rings') {
    const p = new URLSearchParams(params)
    if (v === 'universe') p.delete('view')
    else p.set('view', v)
    replaceParams(p)
  }

  let star = $state<Star | null>(null)

  const asPlaying = (s: Star): Playing => ({
    id: s.id, artist: s.artist, title: s.title, mix: s.mix, duration_s: s.duration ?? 0,
    bpm: s.bpm, key_camelot: s.key, energy: s.energy, has_artwork: s.art ? 1 : 0,
  })
  function playStar(s: Star, siblings: Star[] = [s]) {
    star = s
    play(asPlaying(s), { list: fromList(siblings.map(asPlaying)) })
  }

  /** Genre ids in or below the focus (null: everything, 0: no genre). */
  function within(id: number | null): Set<number> | null {
    if (id === null) return null
    const out = new Set<number>([id])
    const walk = (g: number) => {
      for (const c of genreState.byId.get(g)?.children ?? []) {
        if (!out.has(c)) {
          out.add(c)
          walk(c)
        }
      }
    }
    if (id) walk(id)
    return out
  }
  function shuffle() {
    const ids = within(centre)
    const pool = (universe?.stars ?? []).filter((s) => !ids || ids.has(s.genre))
    if (!pool.length) return
    const s = pool[Math.floor(Math.random() * pool.length)]
    playStar(s, pool)
  }

  // Colour families, as the map assigns them.
  const fam = $derived(tree ? familySlots(tree, genreState.byId) : new Map<number, number>())
  const swatch = (id: number) => {
    const s = slotOf(id, fam, genreState.byId)
    return s < 0 ? 'var(--starlight)' : seriesColor(s)
  }
  const inside = $derived.by(() => {
    if (!tree) return []
    const ids = centre === null ? tree.nodes.filter((n) => !n.parents.length).map((n) => n.id) : (genreState.byId.get(centre)?.children ?? [])
    return ids
      .map((i) => genreState.byId.get(i))
      .filter((n): n is GenreNode => !!n && n.tracks > 0)
      .sort((a, b) => b.tracks - a.tracks)
  })

  function setTab(id: string) {
    const p = new URLSearchParams()
    if (id !== 'map') p.set('tab', id)
    navigate('genres', p)
  }

  // The way the user came (genres can sit under two parents): up and the crumbs follow
  // it, not just the first parent.
  let trail = $state<number[]>([])

  function zoom(id: number | null, path?: number[]) {
    const p = new URLSearchParams(params)
    if (id === null) p.delete('c')
    else p.set('c', String(id))
    if (id === null) trail = []
    else if (path) trail = path
    else if (trail.includes(id)) trail = trail.slice(0, trail.indexOf(id) + 1)
    else if (centre !== null && centre !== 0 && genreState.byId.get(centre)?.children.includes(id)) trail = [...trail, id]
    else trail = id === 0 ? [0] : pathOf(id, genreState.byId).map((n) => n.id)
    replaceParams(p)
    selected = id
  }

  const sel = $derived(selected !== null ? genreState.byId.get(selected) : centre !== null ? genreState.byId.get(centre) : undefined)
  const path = $derived(centre === null ? [] : trail.at(-1) === centre ? trail : centre === 0 ? [0] : pathOf(centre, genreState.byId).map((n) => n.id))
  const upTo = $derived(centre === null ? undefined : (path.at(-2) ?? null))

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

  const crumbs = $derived(path.filter((i) => i !== 0).map((i) => genreState.byId.get(i)).filter((n): n is GenreNode => !!n))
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
        subtitle={view === 'universe'
          ? 'Bubbles are your genres, sized by songs; dots are songs, brighter = more energy. Click to fly in, click a dot to play.'
          : 'Rings are the levels of your tree; arc size is songs in or below. Click to zoom in, the centre to go back up. Hatched: songs with no more specific genre.'}
        head={['Genre', 'Songs in or below', 'Directly', 'Share']}
        {rows}
        wide
      >
        <div class="viewbar">
          <nav class="crumbs small" aria-label="Where you are">
            {#if centre !== null}
              <button class="small upbtn" onclick={() => zoom(upTo ?? null)} aria-label="Up one level"><ChevronLeft size={14} /></button>
            {/if}
            <button class="link" onclick={() => zoom(null)}>Library</button>
            {#each crumbs as c (c.id)} › <button class="link" onclick={() => zoom(c.id)}>{c.name}</button>{/each}
            {#if centre === 0} › No genre{/if}
          </nav>
          <div class="seg" role="group" aria-label="Map style">
            <button class={{ on: view === 'universe' }} aria-pressed={view === 'universe'} onclick={() => setView('universe')}><Orbit size={14} /> Universe</button>
            <button class={{ on: view === 'rings' }} aria-pressed={view === 'rings'} onclick={() => setView('rings')}><CircleDot size={14} /> Rings</button>
          </div>
        </div>
        {#if view === 'universe'}
          <!-- Escape / Backspace anywhere in the map: one level up -->
          <!-- svelte-ignore a11y_no_static_element_interactions -->
          <div
            class="explore"
            onkeydown={(e) => {
              const tag = (e.target as HTMLElement).tagName
              if ((e.key === 'Escape' || e.key === 'Backspace') && centre !== null && tag !== 'INPUT') {
                e.preventDefault()
                zoom(upTo ?? null)
              }
            }}
          >
            <div class="stage">
              <div class="canvasbox">
                <GenreUniverse
                  {tree}
                  {universe}
                  focus={centre}
                  picked={star?.id ?? null}
                  focusPath={path}
                  onfocus={zoom}
                  onplay={(s, sibs) => playStar(s, sibs)}
                />
              </div>
              {#if inside.length}
                <nav class="inside" aria-label={centre === null ? 'Top-level genres' : `Inside ${sel?.name ?? ''}`}>
                  {#each inside as n (n.id)}
                    <button class="gchip" onclick={() => zoom(n.id)}>
                      <span class="dot" style:background={swatch(n.id)}></span>{n.name} <span class="muted">{n.tracks.toLocaleString()}</span>
                    </button>
                  {/each}
                  {#if centre === null && tree.no_genre}
                    <button class="gchip" onclick={() => zoom(0)}><span class="dot none"></span>No genre <span class="muted">{tree.no_genre.toLocaleString()}</span></button>
                  {/if}
                </nav>
              {/if}
              {#if universe?.sampled}
                <p class="small muted">Showing {universe.stars.length.toLocaleString()} of {universe.total.toLocaleString()} songs as dots; bubble sizes count all.</p>
              {/if}
            </div>
            <GenreExplorePanel focus={centre} {star} total={tree.total} noGenre={tree.no_genre} onplay={(s) => playStar(s)} onshuffle={shuffle} />
          </div>
        {:else}
          <div class="mapwrap">
            <Sunburst {tree} centre={centre === 0 ? null : centre} onzoom={zoom} onselect={(id) => (selected = id)} {selected} />
            <GenreExplorePanel focus={selected ?? centre} star={null} total={tree.total} noGenre={tree.no_genre} onplay={(s) => playStar(s)} onshuffle={shuffle} />
          </div>
        {/if}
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
    grid-template-columns: minmax(280px, 560px) minmax(240px, 1fr);
    gap: 1.5rem;
    align-items: start;
  }
  .explore {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(260px, 330px);
    gap: 1.25rem;
    align-items: start;
  }
  @media (max-width: 1000px) {
    .mapwrap,
    .explore {
      grid-template-columns: 1fr;
    }
  }
  .stage {
    min-width: 0;
  }
  .canvasbox {
    height: min(72vh, 760px);
    min-height: 380px;
    border-radius: 12px;
    overflow: hidden;
    box-shadow: inset 0 0 0 1px var(--border);
  }
  .viewbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    margin-bottom: 0.6rem;
    flex-wrap: wrap;
  }
  .crumbs {
    display: flex;
    align-items: center;
    gap: 0.3rem;
    flex-wrap: wrap;
    min-height: 1.8rem;
  }
  .upbtn {
    padding: 0.15rem 0.3rem;
    display: inline-grid;
    place-items: center;
  }
  .seg {
    display: inline-flex;
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
  }
  .seg button {
    border: 0;
    border-radius: 0;
    background: none;
    padding: 0.3rem 0.7rem;
    display: inline-flex;
    gap: 0.35rem;
    align-items: center;
    color: var(--muted);
    font-size: 0.82rem;
  }
  .seg button.on {
    background: var(--surface-3);
    color: var(--text);
  }
  .inside {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.7rem;
  }
  .gchip {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.8rem;
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
  }
  .gchip:hover {
    background: var(--surface-3);
  }
  .dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    flex: none;
  }
  .dot.none {
    background: var(--series-other);
  }
  .explore {
    --starlight: #becce8;
  }
  :global([data-theme='light']) .explore {
    --starlight: #5c6c8a;
  }
  .pad {
    padding: 1rem;
  }
  .small {
    font-size: 0.8rem;
  }
</style>
