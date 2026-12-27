<script lang="ts">
  // Friends whose libraries I can look through, and the way to share mine (M35).
  import { FolderSync, Pencil, RefreshCw, Share2, ShoppingBag, Trash2, TriangleAlert, UserPlus, Users } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { count, date, plural } from '../lib/format'
  import type { Friend, ShareState } from '../lib/friends.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import OpenFriendFile from '../components/OpenFriendFile.svelte'
  import PageHeader from '../components/PageHeader.svelte'

  let friends = $state<Friend[] | null>(null)
  let error = $state<string | null>(null)
  let shared = $state<ShareState | null>(null)
  let wanted = $state(0)
  let looking = $state(false)
  let adding = $state<string | null>(null)

  async function load() {
    error = null
    try {
      ;[friends, shared] = await Promise.all([api.get<Friend[]>('/api/friends'), api.get<ShareState>('/api/share')])
    } catch (e) {
      error = errorText(e)
    }
  }
  void load()
  api.get<{ songs: number }>('/api/wishlist/count').then((w) => (wanted = w.songs)).catch(() => {})
  const both = (f: Friend) => (f.counts && f.songs ? Math.round((100 * (f.counts.owned + f.counts.owned_edit)) / f.songs) : null)

  async function look() {
    looking = true
    try {
      shared = await api.post<ShareState>('/api/share/look')
      friends = await api.get<Friend[]>('/api/friends')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    looking = false
  }
  async function add(file: string) {
    adding = file
    try {
      const { friend } = await api.post<{ friend: number }>('/api/share/add', { file })
      read(friend)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      void load()
    }
    adding = null
  }
  const problem = (id: number) => shared?.problems.find((p) => p.friend === id)
  const strangers = $derived(shared?.problems.filter((p) => p.friend === null) ?? [])

  const read = (id: number) => navigate('friend', { id: String(id) })

  async function rename(f: Friend) {
    const name = await ask({
      title: `Rename ${f.name}`,
      text: `Only you see this name. Empty: "${f.their_name}", as they call themselves.`,
      action: 'Rename',
      input: { label: 'Name', value: f.name },
    })
    if (name === null) return
    try {
      friends = await api.patch<Friend[]>(`/api/friends/${f.id}`, { name })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function remove(f: Friend) {
    const yes = await ask({
      title: `Remove ${f.name}?`,
      text: 'Their song list is removed from Cratewise. Your own songs and their file stay as they are; open the file again to bring the list back.',
      action: 'Remove',
      danger: true,
    })
    if (yes === null) return
    try {
      friends = await api.del<Friend[]>(`/api/friends/${f.id}`)
      toast(`${f.name} removed`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div class="page">
  {#if error}
    <PageHeader title="Friends" />
    <Loading {error} onretry={load} />
  {:else if !friends}
    <PageHeader title="Friends" />
    <Loading rows={3} />
  {:else if !friends.length && !shared?.folder}
    <PageHeader title="Friends" />
    <EmptyState icon={Users} title="See what your friends play" text="Swap libraries as small files. They hold facts about songs, like artist, title and tempo. Never the music itself.">
      <OpenFriendFile primary onread={read} />
      <a class="button big" href="#/share"><Share2 size={18} /> Share my library…</a>
    </EmptyState>
  {:else}
    <PageHeader title="Friends" subtitle="Libraries you can look through. They never mix with your own.">
      <a class="button big" href="#/shopping"><ShoppingBag size={18} /> Shopping list{#if wanted}<span class="num muted">{count(wanted)}</span>{/if}</a>
      <OpenFriendFile onread={read} />
      <a class="button big" href="#/share"><Share2 size={18} /> Share my library…</a>
    </PageHeader>
    {#if shared?.found.length}
      <section aria-label="New in the shared folder">
        <h2>New in the shared folder</h2>
        <ul>
          {#each shared.found as f (f.file)}
            <li class="new">
              <span class="face" aria-hidden="true">{[...f.name][0]?.toUpperCase()}</span>
              <span class="what"><b class="clip">{f.name}</b><span class="muted num">{plural(f.songs, 'song')} · updated {date(f.updated)}</span></span>
              <button class="primary" disabled={adding !== null} onclick={() => add(f.file)}><UserPlus size={17} /> {adding === f.file ? 'Adding…' : 'Add'}<span class="sr-only"> {f.name}</span></button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}
    {#if friends.length}
    <ul aria-label="Friends">
      {#each friends as f (f.id)}
        <li>
          <a href={href('friend', { id: f.id })}>
            <span class="face" aria-hidden="true">{[...f.name][0]?.toUpperCase()}</span>
            <span class="what">
              <b class="clip">{f.name}</b>
              <span class="muted num">{plural(f.songs, 'song')}{#if f.playlists}{' · '}{plural(f.playlists, 'playlist')}{/if}{#if both(f) !== null}{' · '}you have {both(f)} % of them{/if}{' · '}updated {date(f.updated_at)}</span>
              {#if problem(f.id)}<span class="trouble"><TriangleAlert size={15} /> Their newer file: {problem(f.id)!.why} Still showing the last good one.</span>
              {:else if shared?.gone.includes(f.id)}<span class="muted">No longer shared in the folder. You keep the last version.</span>{/if}
            </span>
          </a>
          <button class="icon" title="Rename" aria-label="Rename {f.name}" onclick={() => rename(f)}><Pencil size={17} /></button>
          <button class="icon" title="Remove" aria-label="Remove {f.name}" onclick={() => remove(f)}><Trash2 size={17} /></button>
        </li>
      {/each}
    </ul>
    {:else}
      <p class="muted">Nobody here yet. Friends show up as soon as their file is in the folder.</p>
    {/if}
    {#if shared?.folder}
      <div class="folder">
        <FolderSync size={18} />
        <p>
          <span>Shared folder: <b class="path">{shared.folder}</b></span>
          {#if shared.error}<span class="trouble"><TriangleAlert size={15} /> {shared.error}</span>{/if}
          {#each strangers as p (p.file)}<span class="trouble"><TriangleAlert size={15} /> {p.file}: {p.why}</span>{/each}
        </p>
        <button onclick={look} disabled={looking}><RefreshCw size={16} /> {looking ? 'Looking…' : 'Look now'}</button>
      </div>
    {:else}
      <p class="muted hint">To update a friend's library, open their newer file.</p>
    {/if}
  {/if}
</div>

<style>
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    padding-right: var(--s-4);
    border-radius: var(--radius-lg);
  }
  li:hover {
    background: var(--surface-2);
  }
  li a {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: var(--s-6);
    padding: var(--s-5);
    color: inherit;
    text-decoration: none;
    border-radius: var(--radius-lg);
  }
  .new {
    gap: var(--s-6);
    padding: var(--s-5);
  }
  .new .what {
    flex: 1;
  }
  h2 {
    margin: 0 0 var(--s-3);
  }
  section {
    margin-bottom: var(--s-7);
  }
  .trouble {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    color: var(--warn);
  }
  .folder {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-top: var(--s-7);
    padding-top: var(--s-5);
    border-top: 1px solid var(--border);
    font-size: var(--t-2);
  }
  .folder p {
    flex: 1;
    display: grid;
    gap: var(--s-2);
    min-width: 0;
    margin: 0;
  }
  .path {
    font-size: inherit;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .face {
    flex: none;
    display: grid;
    place-items: center;
    width: var(--control-l);
    height: var(--control-l);
    border-radius: 50%;
    background: var(--accent-row);
    color: var(--text);
    font-size: var(--t-4);
    font-weight: 600;
  }
  .what {
    display: grid;
    min-width: 0;
  }
  b {
    font-size: var(--t-4);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .hint {
    margin-top: var(--s-6);
    font-size: var(--t-2);
  }
</style>
