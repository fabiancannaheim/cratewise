<script lang="ts">
  // A friend's library: search, filter and sort it like the own one, but only to look at.
  import { ArrowLeft, Search, SearchX, Users } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { count, date, plural } from '../lib/format'
  import type { Friend, FriendAbout } from '../lib/friends.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import FactRows from '../components/FactRows.svelte'
  import Loading from '../components/Loading.svelte'
  import Select from '../components/Select.svelte'

  const id = $derived(Number(route.params.get('id')) || 0)
  let friend = $state<Friend | null | undefined>(undefined)
  let about = $state<FriendAbout | null>(null)
  let error = $state<string | null>(null)
  let total = $state<number | null>(null)

  async function load(of: number) {
    error = null
    try {
      const [all, more] = await Promise.all([api.get<Friend[]>('/api/friends'), api.get<FriendAbout>(`/api/friends/${of}/about`)])
      if (of !== id) return
      friend = all.find((f) => f.id === of) ?? null
      about = more
    } catch (e) {
      if (of === id) error = errorText(e)
    }
  }
  $effect(() => {
    friend = undefined
    void load(id)
  })

  // What is looked for is in the address, so Back and a reload keep it.
  const q = $derived(route.params.get('q') ?? '')
  const genre = $derived(route.params.get('genre') ?? '')
  const list = $derived(route.params.get('list') ?? '')
  const sort = $derived(route.params.get('sort') ?? (list ? 'place' : 'artist'))
  const desc = $derived(route.params.get('desc') === 'true')
  function set(change: Record<string, string>) {
    const next = new URLSearchParams(route.params)
    for (const [k, v] of Object.entries(change)) v ? next.set(k, v) : next.delete(k)
    replaceParams(next)
  }
  let typed = $state(route.params.get('q') ?? '')
  let later: ReturnType<typeof setTimeout> | undefined
  function search() {
    clearTimeout(later)
    later = setTimeout(() => set({ q: typed.trim() }), 150)
  }
  function reset() {
    clearTimeout(later)
    typed = ''
    set({ q: '', genre: '', list: '', sort: '', desc: '' })
  }
  const params = $derived({ ...(q && { q }), ...(genre && { genre }), ...(list && { playlist: list }) })
  const narrowed = $derived(!!(q || genre || list))
</script>

{#if error}
  <div class="page"><Loading {error} onretry={() => load(id)} /></div>
{:else if friend === null}
  <div class="page">
    <EmptyState icon={Users} title="This friend isn't here any more" text="Open their file again to bring the library back."><a class="button" href="#/friends">Go to Friends</a></EmptyState>
  </div>
{:else if friend}
  <div class="friend">
    <header>
      <a class="button ghost icon" href="#/friends" title="All friends" aria-label="All friends"><ArrowLeft size={18} /></a>
      <div class="who">
        <h1>{friend.name}</h1>
        <p class="muted num">{plural(friend.songs, 'song')} · updated {date(friend.updated_at)}</p>
      </div>
      <p class="tag"><Users size={16} /> A friend's library, only to look at</p>
    </header>
    <div class="bar" role="search">
      <label class="find"><Search size={16} /><input type="search" placeholder="Search {friend.name}'s songs" aria-label="Search {friend.name}'s songs" bind:value={typed} oninput={search} /></label>
      {#if about?.genres.length}
        <Select label="Genre" value={genre} filter onchange={(v) => set({ genre: v })} options={[{ value: '', label: 'Any genre' }, ...about.genres.map((g) => ({ value: g.name, label: g.name, hint: count(g.songs) }))]} />
      {/if}
      {#if about?.playlists.length}
        <Select label="Playlist" value={list} filter={about.playlists.length > 12} onchange={(v) => set({ list: v, sort: '', desc: '' })} options={[{ value: '', label: 'All songs' }, ...about.playlists.map((p) => ({ value: String(p.id), label: p.name, hint: count(p.songs) }))]} />
      {/if}
      {#if narrowed}<button class="ghost" onclick={reset}>Reset</button>{/if}
      <span class="muted num sum" role="status">{#if narrowed && total !== null}{plural(total, 'song')}{/if}</span>
    </div>
    <FactRows
      url="/api/friends/{id}/tracks"
      {params}
      {sort}
      {desc}
      label="{friend.name}'s songs"
      onsort={(by) => set({ sort: by, desc: sort === by && !desc ? 'true' : '' })}
      ontotal={(n) => (total = n)}
    >
      {#snippet empty()}
        {#if narrowed}
          <EmptyState icon={SearchX} title="No songs match" text="Try fewer words, or start over."><button onclick={reset}>Show all songs</button></EmptyState>
        {:else}
          <EmptyState icon={Users} title="No songs in this library" text="Ask your friend for a new file once Cratewise has read their music." />
        {/if}
      {/snippet}
    </FactRows>
  </div>
{:else}
  <div class="page"><Loading rows={8} /></div>
{/if}

<style>
  .friend {
    height: 100%;
    display: flex;
    flex-direction: column;
    border-top: 3px solid var(--accent);
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-6) var(--s-6) var(--s-5);
  }
  .who {
    flex: 1;
    min-width: 0;
  }
  h1 {
    margin: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  p {
    margin: 0;
  }
  .tag {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    font-size: var(--t-2);
    color: var(--text);
  }
  .tag :global(svg) {
    color: var(--accent);
  }
  .bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
    padding: 0 var(--s-6) var(--s-5);
  }
  .find {
    flex: 0 1 22rem;
    position: relative;
    display: flex;
    align-items: center;
    color: var(--muted);
  }
  .find :global(svg) {
    position: absolute;
    left: var(--s-4);
    pointer-events: none;
  }
  .find input {
    width: 100%;
    padding-left: var(--s-8);
  }
  .sum {
    margin-left: auto;
  }
</style>
