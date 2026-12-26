<script lang="ts">
  // Library → Add to playlist: one click on an own playlist, or a new one.
  import { ListMusic, Plus } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Playlist } from '../lib/api'
  import { addToPlaylist, createPlaylist, tracks } from '../lib/playlists'
  import Dialog from './Dialog.svelte'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let own = $state<Playlist[] | null>(null)
  let error = $state<string | null>(null)
  let name = $state('')
  let busy = $state(false)
  let find = $state('')
  const listed = $derived((own ?? []).filter((p) => p.name.toLowerCase().includes(find.trim().toLowerCase())))

  onMount(async () => {
    try {
      own = (await api.get<Playlist[]>('/api/playlists')).filter((p) => p.source === 'own')
    } catch (e) {
      error = errorText(e)
    }
  })

  async function run(work: () => Promise<boolean>) {
    if (busy) return
    busy = true
    if (await work()) onclose()
    busy = false
  }
  function create(e: SubmitEvent) {
    e.preventDefault()
    if (name.trim()) run(() => createPlaylist(name.trim(), { track_ids: ids }))
  }
</script>

<Dialog title="Add {tracks(ids.length)} to a playlist" {onclose}>
  <form onsubmit={create}>
    <input bind:value={name} placeholder="New playlist" aria-label="Name of a new playlist" maxlength="200" />
    <button type="submit" disabled={busy || !name.trim()}><Plus size={14} /> Create</button>
  </form>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if own?.length}
    {#if own.length > 8}<input class="find" type="search" placeholder="Find a playlist…" aria-label="Find a playlist" bind:value={find} />{/if}
    <ul>
      {#each listed as p (p.id)}
        <li>
          <button class="ghost" disabled={busy} onclick={() => run(() => addToPlaylist(p, ids))}>
            <ListMusic size={15} /> <span class="name">{p.name}</span> <span class="muted num">{tracks(p.track_count)}</span>
          </button>
        </li>
      {:else}<li class="muted">No playlist is called that.</li>{/each}
    </ul>
  {:else if own}
    <p class="muted">You have no playlists of your own yet. Give the first one a name.</p>
  {/if}
  {#snippet buttons()}<button onclick={onclose}>Cancel</button>{/snippet}
</Dialog>

<style>
  form {
    display: flex;
    gap: var(--s-3);
  }
  form input {
    flex: 1;
  }
  .find {
    width: 100%;
    margin-top: var(--s-5);
  }
  .find + ul {
    margin-top: var(--s-3);
  }
  ul {
    max-height: 40vh;
    margin: var(--s-5) 0 0;
    padding: var(--s-2);
    overflow: auto;
    list-style: none;
    border-radius: var(--radius);
    background: var(--well);
  }
  li button {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    width: 100%;
    justify-content: flex-start;
  }
  .name {
    flex: 1;
    overflow: hidden;
    text-align: left;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
