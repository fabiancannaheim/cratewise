<script lang="ts">
  // The copies of the database, and bringing one back (D-149). Also the only page there is when the
  // database can't be opened (`closed`).
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { bytes, count } from '../lib/format'
  import { toast } from '../lib/toast.svelte'
  import Loading from './Loading.svelte'

  type Copy = { name: string; why: string; at: string; bytes: number; songs: number | null }
  type Got = { damaged: boolean; closed: boolean; folder: string; copies: Copy[] }

  let { closed = false }: { closed?: boolean } = $props()

  let got = $state.raw<Got | null>(null)
  let failed = $state<string | null>(null)
  let going = $state('')

  const WHY: Record<string, string> = {
    update: 'Before an update',
    restore: 'Before you went back',
    answers: 'Before answers were taken in',
    rekordbox: 'Before an import from Rekordbox',
  }
  const day = (at: string) => new Date(at).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
  const time = (at: string) => new Date(at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })

  async function load() {
    failed = null
    try {
      got = await api.get<Got>('/api/backups')
    } catch (e) {
      failed = errorText(e)
    }
  }
  onMount(() => void load())

  async function restore(c: Copy) {
    const text = closed
      ? 'Genres, answers, playlists and cues will be as they were then. The damaged database is kept in the folder with the copies.'
      : 'Genres, answers, playlists and cues will be as they were then; what you did since is gone. Today’s state is kept as a copy, so you can come back to it. Your music files stay where they are.'
    if (!(await ask({ title: `Go back to ${day(c.at)}, ${time(c.at)}?`, text, action: 'Restore', danger: true }))) return
    going = c.name
    try {
      await api.post('/api/backups/restore', { name: c.name })
      location.hash = '#/settings?to=backups&done=1'
      location.reload() // everything on the screen was about the other state
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      going = ''
      void load()
    }
  }

  onMount(() => {
    if (!location.hash.includes('done=1')) return
    history.replaceState(null, '', '#/settings?to=backups')
    toast('Restored. The state before it is in the list as “Before you went back”.', { timeout: 10_000 })
  })
</script>

<h1>{closed ? 'The library can’t be opened' : 'Backups'}</h1>
{#if closed}
  <p class="lead">
    Cratewise’s database is damaged, for example by a full drive or a power cut. Your music files are not affected.
    Go back to one of the copies below; the newest is usually the right one.
  </p>
{:else}
  <p class="lead">
    Cratewise copies its database every day: genres, answers, playlists, cues and beat grids. It keeps the last seven
    days, then one a week and one a month for a year. Your music is not in it, so back that up yourself.
  </p>
  {#if got?.damaged}<p class="bad" role="alert">Today’s copy didn’t work out, because part of the database can’t be read. Go back to the newest copy to repair it.</p>{/if}
{/if}

{#if !got}<Loading error={failed} onretry={load} height="52px" rows={4} />
{:else if !got.copies.length}
  <p>There is no copy yet. {closed ? 'Please ask for help before you change anything in this folder:' : 'The first one is made the next time Cratewise starts with songs in the library, in:'} <span class="path">{got.folder}</span></p>
{:else}
  {#if going}<p role="status">Restoring… This can take a minute. Please leave Cratewise open.</p>{/if}
  <ul>
    {#each got.copies as c, i (c.name)}
      <li>
        <div>
          <b>{day(c.at)}</b>
          <span class="muted">{time(c.at)}{#if WHY[c.why]}, {WHY[c.why].toLowerCase()}{/if}</span>
        </div>
        <span class="muted facts">{c.songs === null ? '' : `${count(c.songs)} ${c.songs === 1 ? 'song' : 'songs'}, `}{bytes(c.bytes)}</span>
        <button class={{ primary: closed && !i }} disabled={!!going} onclick={() => restore(c)} aria-label="Restore {day(c.at)}, {time(c.at)}">{going === c.name ? 'Restoring…' : 'Restore…'}</button>
      </li>
    {/each}
  </ul>
  <p class="muted">They are in <span class="path">{got.folder}</span></p>
{/if}

<style>
  p {
    margin: 0;
  }
  .lead {
    margin-bottom: var(--s-6);
    color: var(--muted);
  }
  .bad {
    margin-bottom: var(--s-5);
    color: var(--bad);
  }
  ul {
    margin: 0 0 var(--s-5);
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-3) 0;
    border-top: 1px solid var(--border);
  }
  li div {
    display: grid;
    flex: 1;
    min-width: 0;
  }
  .facts {
    font-variant-numeric: tabular-nums;
  }
  .path {
    overflow-wrap: anywhere;
  }
</style>
