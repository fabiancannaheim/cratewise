<script lang="ts">
  // A friend's library: search, filter and sort it like the own one, but only to look at.
  import { ArrowLeft, Check, Search, SearchX, ShoppingBag, Users } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { count, date, plural } from '../lib/format'
  import type { Compared, Facts, Friend, FriendAbout } from '../lib/friends.svelte'
  import { jobState, whenJobDone } from '../lib/jobs.svelte'
  import { toast } from '../lib/toast.svelte'
  import { navigate, replaceParams, route } from '../lib/router.svelte'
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
  // Which of these songs I have. Worked out in the background when a library has changed.
  let compared = $state<Compared | null>(null)
  let stamp = $state(0)
  let off = () => {}
  const working = $derived(jobState.jobs.find((j) => j.id === compared?.job))
  async function compare(of: number) {
    off()
    try {
      const got = await api.post<Compared>(`/api/friends/${of}/compare`)
      if (of !== id) return
      compared = got
      if (got.job === null) return
      off = whenJobDone(got.job, async () => {
        const done = await api.get<Compared>(`/api/friends/${of}/compare`).catch(() => null)
        if (of !== id) return
        compared = done
        stamp++
        // Answered while it was running: what was compared doesn't know that yet.
        if (answered && done && !done.fresh) {
          answered = false
          void compare(of)
        }
      })
    } catch {
      if (of === id) compared = null // the songs are still worth looking at
    }
  }
  $effect(() => {
    friend = undefined
    compared = null
    void load(id)
    void compare(id)
    return () => {
      off()
      clearTimeout(later) // what was typed is for this friend
    }
  })
  const GROUPS = [
    { id: '', name: 'All' },
    { id: 'theirs', name: 'Only they' },
    { id: 'both', name: 'We both' },
    { id: 'mine', name: 'Only I' },
    { id: 'unsure', name: 'Not sure' },
  ]
  function inGroup(group: string): number | undefined {
    const c = compared?.counts
    if (!group) return friend?.songs
    if (!c) return undefined
    return group === 'theirs' ? c.missing : group === 'both' ? c.owned + c.owned_edit : group === 'mine' ? c.mine : c.uncertain
  }
  let answered = false
  async function answer(s: Facts, track: number, verdict: 'same' | 'not' | 'clear'): Promise<Facts | undefined> {
    const of = id
    try {
      const got = await api.post<{ song: Facts; counts: Compared['counts'] }>(`/api/friends/${of}/tracks/${s.id}/decision`, { track_id: track, verdict })
      if (of !== id) return
      answered = true
      if (compared && got.counts) compared.counts = got.counts
      return got.song
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function want(s: Facts): Promise<number | null | undefined> {
    try {
      if (s.wanted) {
        await api.post('/api/wishlist/remove', { ids: [s.wanted] })
        toast(`Off the shopping list: ${s.title}`)
        return null
      }
      const { added } = await api.post<{ added: number[] }>('/api/wishlist', { friend: id, songs: [s.id] })
      toast(`On the shopping list: ${s.title}`, { action: { label: 'Show the list', run: () => navigate('shopping') } })
      return added[0]
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  // What is looked for is in the address, so Back and a reload keep it.
  const q = $derived(route.params.get('q') ?? '')
  const genre = $derived(route.params.get('have') === 'mine' ? '' : (route.params.get('genre') ?? ''))
  const have = $derived(route.params.get('have') ?? '')
  const mine = $derived(have === 'mine')
  const list = $derived(mine ? '' : (route.params.get('list') ?? ''))
  const sort = $derived(route.params.get('sort') ?? (list ? 'place' : have === 'theirs' ? 'fit' : 'artist'))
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
  const params = $derived({ ...(q && { q }), ...(genre && { genre }), ...(list && { playlist: list }), ...(have && !mine && { have }) })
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
      <a class="button" href="#/shopping"><ShoppingBag size={17} /> Shopping list</a>
    </header>
    <div class="bar">
      <div class="seg" role="group" aria-label="Which songs">
        {#each GROUPS as g (g.id)}
          {@const n = inGroup(g.id)}
          <button aria-pressed={have === g.id} disabled={!!g.id && !compared?.counts} onclick={() => set({ have: g.id, sort: '', desc: '' })}>{g.name}{#if n !== undefined}<span class="num n">{count(n)}</span>{/if}</button>
        {/each}
      </div>
      <span class="muted num" role="status">
        {#if working && compared?.job}Comparing with my library{#if working.total}, {Math.floor((100 * working.done) / working.total)} %{/if}…{/if}
      </span>
      {#if compared && !compared.job && !compared.counts}<button onclick={() => compare(id)}>Compare with my library</button>{/if}
    </div>
    <div class="bar" role="search">
      <label class="find"><Search size={16} /><input type="search" placeholder="Search {mine ? 'my' : `${friend.name}'s`} songs" aria-label="Search {mine ? 'my' : `${friend.name}'s`} songs" bind:value={typed} oninput={search} /></label>
      {#if about?.genres.length && !mine}
        <Select label="Genre" value={genre} filter onchange={(v) => set({ genre: v })} options={[{ value: '', label: 'Any genre' }, ...about.genres.map((g) => ({ value: g.name, label: g.name, hint: count(g.songs) }))]} />
      {/if}
      {#if about?.playlists.length && !mine}
        <Select label="Playlist" value={list} filter={about.playlists.length > 12} onchange={(v) => set({ list: v, sort: '', desc: '' })} options={[{ value: '', label: 'All songs' }, ...about.playlists.map((p) => ({ value: String(p.id), label: p.name, hint: count(p.songs) }))]} />
      {/if}
      {#if narrowed}<button class="ghost" onclick={reset}>Reset</button>{/if}
      <span class="muted num sum" role="status">{#if narrowed && total !== null}{plural(total, 'song')}{/if}</span>
    </div>
    <FactRows
      url="/api/friends/{id}/{mine ? 'mine' : 'tracks'}"
      {stamp}
      onwant={mine ? undefined : want}
      onanswer={mine ? undefined : answer}
      judge={have === 'unsure'}
      reasons={have === 'theirs'}
      {params}
      {sort}
      {desc}
      label={mine ? `My songs that ${friend.name} doesn't have` : `${friend.name}'s songs`}
      onsort={(by) => set({ sort: by, desc: sort === by && !desc ? 'true' : '' })}
      ontotal={(n) => (total = n)}
    >
      {#snippet empty()}
        {#if narrowed}
          <EmptyState icon={SearchX} title="No songs match" text="Try fewer words, or start over."><button onclick={reset}>Show all songs</button></EmptyState>
        {:else if have}
          <EmptyState icon={Check} title={have === 'theirs' ? 'You have every song of theirs' : have === 'mine' ? 'They have every song of yours' : have === 'both' ? 'No song in common' : 'Nothing to be unsure about'} text="The other groups show the rest." />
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
  .n {
    margin-left: var(--s-3);
    font-weight: 400;
    color: var(--muted);
  }
  .sum {
    margin-left: auto;
  }
</style>
