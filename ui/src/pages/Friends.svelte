<script lang="ts">
  // Friends whose libraries I can look through, and the way to share mine (M35).
  import { Pencil, Share2, Trash2, Users } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { date, plural } from '../lib/format'
  import type { Friend } from '../lib/friends.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import OpenFriendFile from '../components/OpenFriendFile.svelte'
  import PageHeader from '../components/PageHeader.svelte'

  let friends = $state<Friend[] | null>(null)
  let error = $state<string | null>(null)

  async function load() {
    error = null
    try {
      friends = await api.get<Friend[]>('/api/friends')
    } catch (e) {
      error = errorText(e)
    }
  }
  void load()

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
  {:else if !friends.length}
    <PageHeader title="Friends" />
    <EmptyState icon={Users} title="See what your friends play" text="Swap libraries as small files. They hold facts about songs, like artist, title and tempo. Never the music itself.">
      <OpenFriendFile primary onread={read} />
      <a class="button big" href="#/share"><Share2 size={18} /> Share my library…</a>
    </EmptyState>
  {:else}
    <PageHeader title="Friends" subtitle="Libraries you can look through. They never mix with your own.">
      <OpenFriendFile onread={read} />
      <a class="button big" href="#/share"><Share2 size={18} /> Share my library…</a>
    </PageHeader>
    <ul aria-label="Friends">
      {#each friends as f (f.id)}
        <li>
          <a href={href('friend', { id: f.id })}>
            <span class="face" aria-hidden="true">{[...f.name][0]?.toUpperCase()}</span>
            <span class="what">
              <b class="clip">{f.name}</b>
              <span class="muted num">{plural(f.songs, 'song')}{#if f.playlists}{' · '}{plural(f.playlists, 'playlist')}{/if}{' · '}updated {date(f.updated_at)}</span>
            </span>
          </a>
          <button class="icon" title="Rename" aria-label="Rename {f.name}" onclick={() => rename(f)}><Pencil size={17} /></button>
          <button class="icon" title="Remove" aria-label="Remove {f.name}" onclick={() => remove(f)}><Trash2 size={17} /></button>
        </li>
      {/each}
    </ul>
    <p class="muted hint">To update a friend's library, open their newer file.</p>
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
