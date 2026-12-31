<script lang="ts">
  // The library's anatomy (D-106): all attributes at once, for one song, a genre or any filter, and
  // which of them go together in the user's own music. A click on one tells more and plays its extremes.
  import { ArrowLeft, Play } from '@lucide/svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import { plural } from '../lib/format'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import { fromList, play, player } from '../lib/player.svelte'
  import { navigate, replaceParams, route } from '../lib/router.svelte'
  import { dim, dims, GROUPS, limitChange, loadDims } from '../lib/space/dims.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import Select from '../components/Select.svelte'
  import AttributeRing, { GROUP_COLOR, type Mark, type Tie } from '../components/charts/AttributeRing.svelte'

  type Anatomy = { total: number; songs: number; dims: Mark[]; ties: Tie[] }
  void loadDims()
  loadGenres().catch(() => {})

  let name = $state('')
  // ---- whose shape: a song, or whatever the Library's filters in the address say
  const song = $derived(Number(route.params.get('song')) || null)
  const query = $derived.by(() => {
    if (song) return `ids=${song}`
    const q = new URLSearchParams(route.params)
    q.delete('song')
    return q.toString()
  })
  const genre = $derived(route.params.get('genre'))
  const options = $derived([
    { value: 'all', label: 'All music' },
    ...(song ? [{ value: 'song', label: name || 'This song' }] : []),
    ...(player.track && player.track.id !== song ? [{ value: 'playing', label: `Playing: ${player.track.title}` }] : []),
    ...(!song && query && !(genre && query === `genre=${genre}`) ? [{ value: 'filter', label: 'The songs you filtered' }] : []),
    ...(genreState.tree?.nodes ?? []).filter((g) => g.tracks >= 5).sort((a, b) => b.tracks - a.tracks).slice(0, 60).map((g) => ({ value: `g${g.id}`, label: g.name, hint: g.tracks.toLocaleString(), group: 'Genres' })),
  ])
  const subject = $derived(song ? 'song' : !query ? 'all' : genre && query === `genre=${genre}` ? `g${genre}` : 'filter')
  function choose(v: string) {
    if (v === 'all') replaceParams(new URLSearchParams())
    else if (v === 'playing' && player.track) replaceParams(new URLSearchParams({ song: String(player.track.id) }))
    else if (v.startsWith('g')) replaceParams(new URLSearchParams({ genre: v.slice(1) }))
  }

  let found = $state.raw<(Anatomy & { of: string }) | null>(null)
  const fresh = $derived(found?.of === query) // else the ring still shows the ones before
  let error = $state<string | null>(null)
  let again = $state(0)
  $effect(() => {
    const [q, id] = [query, song]
    void again
    let gone = false
    error = null
    Promise.all([api.get<Anatomy>(`/api/tracks/anatomy${q ? `?${q}` : ''}`), id ? api.get<Track>(`/api/tracks/${id}`) : null]).then(
      ([a, t]) => {
        if (gone) return
        found = { ...a, of: q }
        name = t ? (t.title ?? t.filename) : ''
      },
      (e) => !gone && (error = errorText(e)),
    )
    return () => (gone = true)
  })
  const who = $derived(subject === 'song' ? name : subject === 'all' ? 'All music' : subject === 'filter' ? 'The songs you filtered' : (genreState.byId.get(Number(genre))?.name ?? 'This genre'))

  // ---- in words
  let chosen = $state<string | null>(null)
  const here = $derived(found?.dims.find((d) => d.key === chosen) ?? null)
  const about = $derived(here ? dim(here.key) : null)
  const standing = (at: number) => (Math.abs(at - 0.5) < 0.06 ? 'about as in your whole library' : `${at > 0.5 ? 'more' : 'less'} than ${Math.min(99, Math.round((at > 0.5 ? at : 1 - at) * 100))} % of your songs`)
  const striking = $derived(subject === 'all' || !fresh ? [] : [...(found?.dims ?? [])].filter((d) => d.at !== null && Math.abs(d.at - 0.5) > 0.12).sort((a, b) => Math.abs(b.at! - 0.5) - Math.abs(a.at! - 0.5)).slice(0, 7))
  const mine = $derived((found?.ties ?? []).filter((t) => !chosen || t[0] === chosen || t[1] === chosen).slice(0, 8))
  const strength = (r: number) => (Math.abs(r) > 0.7 ? 'nearly always' : Math.abs(r) > 0.5 ? 'often' : 'a little')

  /** The tenth of the library with the most or the least of it. */
  const ends = (high: boolean) => limitChange(new URLSearchParams(), here!.key, high ? [here!.high, Infinity] : [-Infinity, here!.low + 1e-3])
  async function hear(high: boolean) {
    try {
      const got = await api.get<TrackPage>(`/api/tracks?${new URLSearchParams({ dims: ends(high).dims!, limit: '100' })}`)
      if (!got.items.length) return void toast('No song there.')
      play(got.items[Math.floor(Math.random() * got.items.length)], { list: fromList(got.items) })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div class="anatomy">
  <header>
    <button class="ghost icon" aria-label="Back" title="Back" onclick={() => history.back()}><ArrowLeft size={18} /></button>
    <h1>Anatomy</h1>
    <Select label="Whose shape" filter value={subject} {options} onchange={choose} />
    {#if found && fresh}<span class="muted num">{subject === 'song' ? 'against' : `${plural(found.songs, 'song')} of`} {found.total.toLocaleString()}</span>{/if}
  </header>
  {#if error}
    <Loading {error} onretry={() => again++} />
  {:else if !found || !dims.loaded}
    <div class="wait"><Loading /></div>
  {:else if !found.dims.length}
    <EmptyState title="Nothing measured yet" text="Once your music has been analyzed, its attributes show up here.">
      <a class="button" href="#/jobs">Go to Activity</a>
    </EmptyState>
  {:else}
    <div class="body">
      <div class="picture">
        <AttributeRing marks={found.dims} ties={found.ties} {chosen} label="All attributes in a ring, for {who}. The panel beside it says the same in words." onchoose={(k) => (chosen = k === chosen ? null : k)} />
      </div>
      <aside aria-label="In words">
        <Select label="Attribute" filter wide value={chosen ?? ''} options={[{ value: '', label: 'Every attribute' }, ...found.dims.map((d) => ({ value: d.key, label: dim(d.key).name, group: GROUPS[dim(d.key).group] }))]} onchange={(k) => (chosen = k || null)} />
        {#if here && about}
          <section>
            <h2><i style:background={GROUP_COLOR[about.group]}></i>{about.name}</h2>
            <p class="muted">From {about.low} to {about.high}{#if about.models}. Guessed by a sound model, not measured{/if}</p>
            {#if about.known < found.total}<p class={{ gap: about.known < found.total * 0.9 }}>Known for {about.known.toLocaleString()} of {found.total.toLocaleString()} songs.{#if about.known < found.total * 0.9} A genre without values isn’t “zero” here. <a href="#/info">Measure the rest</a>{/if}</p>{/if}
            {#if subject !== 'all' && fresh}<p>{who}: {here.at === null ? 'not known' : standing(here.at)}</p>{/if}
            <div class="buttons">
              <button onclick={() => hear(true)}><Play size={16} /> Hear the {about.high} end</button>
              <button onclick={() => hear(false)}><Play size={16} /> Hear the {about.low} end</button>
              <button onclick={() => navigate('library', { dims: ends(true).dims! })}>Show the top tenth in the Library</button>
            </div>
          </section>
        {:else if striking.length}
          <section>
            <h2>What stands out</h2>
            <ul>
              {#each striking as d (d.key)}
                <li><button class="ghost" onclick={() => (chosen = d.key)}><i style:background={GROUP_COLOR[dim(d.key).group]}></i><span><b>{dim(d.key).name}</b><span class="muted">{standing(d.at!)}</span></span></button></li>
              {/each}
            </ul>
          </section>
        {:else if subject !== 'all' && fresh}
          <section><h2>What stands out</h2><p class="muted">Nothing: {who} is much like your whole library.</p></section>
        {/if}
        <section>
          <h2>{chosen ? 'Goes together with' : 'What goes together in your music'}</h2>
          {#if mine.length}
            <ul>
              {#each mine as [a, b, r] (a + b)}
                {@const other = a === chosen ? b : a}
                <li>
                  <button class="ghost" onclick={() => (chosen = other)}>
                    <i class={{ line: true, against: r < 0 }}></i>
                    <span><b>{chosen ? dim(other).name : `${dim(a).name} and ${dim(b).name}`}</b><span class="muted">{r > 0 ? 'rise together' : 'one up, the other down'}, {strength(r)}</span></span>
                  </button>
                </li>
              {/each}
            </ul>
          {:else}<p class="muted">Nothing strong enough to hear.</p>{/if}
        </section>
      </aside>
    </div>
    <p class="how">
      The dashed circle is the middle of your library. Bars outwards: more than usual, inwards: less.
      Lines join attributes that rise together, <span class="other">orange</span> ones go against each other. It says what is common in your music, not why.
    </p>
  {/if}
</div>

<style>
  .gap { color: var(--warn); }
  .anatomy {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    height: 100%;
    min-height: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-6) var(--s-7) 0;
  }
  h1 {
    margin: 0;
    font-size: var(--t-5);
  }
  .body {
    flex: 1;
    display: grid;
    grid-template-columns: minmax(0, 1fr) 320px;
    gap: var(--s-6);
    min-height: 0;
    padding: 0 var(--s-7);
  }
  .picture {
    min-height: 0;
  }
  .wait {
    padding: 0 var(--s-7);
  }
  aside {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    min-height: 0;
    overflow-y: auto;
  }
  aside > :global(*) {
    flex-shrink: 0;
  }
  h2 {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin: 0 0 var(--s-3);
    font-size: var(--t-4);
  }
  section p {
    margin: 0 0 var(--s-3);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li button {
    width: 100%;
    height: auto;
    justify-content: flex-start;
    gap: var(--s-4);
    padding: var(--s-3);
    text-align: left;
    white-space: normal;
  }
  li span {
    display: block;
    font-weight: 400;
  }
  li .muted {
    font-size: var(--t-2);
  }
  i {
    flex: none;
    width: var(--s-4);
    height: var(--s-4);
    border-radius: var(--r-full);
  }
  .line {
    height: 3px;
    background: var(--accent);
  }
  .against {
    background: var(--series-2);
  }
  .buttons {
    display: grid;
    gap: var(--s-3);
  }
  .how {
    margin: 0;
    padding: 0 var(--s-7) var(--s-5);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .other {
    border-bottom: 2px solid var(--series-2);
  }
</style>
