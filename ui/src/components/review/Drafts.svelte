<script lang="ts">
  // Playlists an AI assistant proposes (D-124). They become playlists only here, by a yes.
  import { Check, Play, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Track } from '../../lib/api'
  import { fromList, play, type Playing } from '../../lib/player.svelte'
  import { href } from '../../lib/router.svelte'
  import { songs } from '../../lib/review.svelte'
  import { toast } from '../../lib/toast.svelte'
  import SongRows from '../SongRows.svelte'

  type Draft = { id: number; name: string; note: string | null; songs: Track[] }
  const FIRST = 5
  let drafts = $state<Draft[]>([])
  let whole = $state<number[]>([])
  let busy = $state(false)

  async function load() {
    try {
      drafts = await api.get<Draft[]>('/api/assistants/drafts')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => void load())

  const listen = (d: Draft) => play(d.songs[0] as unknown as Playing, { list: fromList(d.songs as unknown as Playing[]) })

  async function settle(d: Draft, take: boolean) {
    busy = true
    try {
      const { playlist } = await api.post<{ playlist: number | null }>(`/api/assistants/drafts/${d.id}`, { take })
      drafts = drafts.filter((x) => x.id !== d.id)
      toast(take ? `“${d.name}” is one of your playlists now.` : `“${d.name}” is dropped.`, {
        action: { label: 'Undo', run: () => void undo(d) },
      })
      if (playlist !== null && !drafts.length) made = { id: playlist, name: d.name }
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      await load()
    }
    busy = false
  }
  async function undo(d: Draft) {
    try {
      await api.post(`/api/assistants/drafts/${d.id}/undo`, {})
      made = null
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    await load()
  }
  let made = $state<{ id: number; name: string } | null>(null)
</script>

{#if drafts.length || made}
  <section aria-label="Playlists from your assistant">
    {#if drafts.length}<h2>{drafts.length === 1 ? 'Your assistant drafted a playlist' : `Your assistant drafted ${drafts.length} playlists`}</h2>{/if}
    {#if made && !drafts.length}<p><a href={href('playlists', { id: made.id })}>Open “{made.name}”</a></p>{/if}
    {#each drafts as d (d.id)}
      <article aria-label={d.name}>
        <div class="head">
          <div class="what">
            <h3>{d.name}</h3>
            <p>{songs(d.songs.length)}{d.note ? `. ${d.note}` : ''}</p>
          </div>
          <button class="ghost" disabled={!d.songs.length} onclick={() => listen(d)}><Play size={16} /> Listen</button>
          <button class="primary" disabled={busy || !d.songs.length} onclick={() => settle(d, true)}><Check size={16} /> Make it a playlist</button>
          <button class="ghost" disabled={busy} onclick={() => settle(d, false)}><X size={16} /> Drop it</button>
        </div>
        <SongRows songs={whole.includes(d.id) ? d.songs : d.songs.slice(0, FIRST)} label="Songs of {d.name}" note={(t) => t.genre_names ?? ''} />
        {#if d.songs.length > FIRST && !whole.includes(d.id)}<button class="ghost more" onclick={() => (whole = [...whole, d.id])}>Show all {d.songs.length}</button>{/if}
      </article>
    {/each}
  </section>
{/if}

<style>
  section {
    margin-top: var(--s-9);
  }
  h2,
  h3,
  p {
    margin: 0;
  }
  h3 {
    font-size: var(--t-4);
  }
  p {
    color: var(--muted);
  }
  article {
    margin-top: var(--s-6);
  }
  .head {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding-bottom: var(--s-4);
    border-bottom: 1px solid var(--border);
  }
  .what {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .more {
    margin-top: var(--s-4);
  }
</style>
