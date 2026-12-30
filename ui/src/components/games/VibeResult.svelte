<script lang="ts">
  // The end of "Collect the vibe" (D-140): what you collected, more like it, and what it becomes: a genre, a playlist, or nothing.
  import { onMount } from 'svelte'
  import { X } from '@lucide/svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { createPlaylist } from '../../lib/playlists'
  import { titleOf, type Game, type Moved, type Song, type VibeReport } from '../../lib/games'
  import GenrePicker from '../GenrePicker.svelte'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'

  let { game, hear, onsettled }: { game: Game; hear: (s: Song) => void; onsettled: (step: number, moved: Moved[]) => void } = $props()

  let report = $state.raw<VibeReport | null>(null)
  let use = $state<number[]>([])
  let name = $state('')
  let parent = $state<{ id: number; name: string } | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    error = null
    try {
      report = await api.get<VibeReport>(`/api/games/${game.id}/proposal`)
      use = report.songs.map((s) => s.id)
      // Most of them are in one genre: the new one is probably a corner of it.
      const home = report.live[0]
      if (home && home.songs > report.songs.length / 2) parent = home
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const called = $derived(name.trim())
  const known = $derived(called ? [...genreState.byId.values()].find((g) => g.name.toLowerCase() === called.toLowerCase()) : undefined)
  const songs = $derived([...(report?.songs ?? []), ...(report?.more ?? [])].filter((s) => use.includes(s.id)))

  async function settle(as: string | null) {
    if (busy) return
    busy = true
    const was = new Map(genreState.byId)
    const r = await genreChange(() => api.post<{ step: number }>(`/api/games/${game.id}/collect`, { name: as, parent_id: known ? null : (parent?.id ?? null), songs: songs.map((s) => s.id) }))
    busy = false
    if (!r) return
    const g = as ? [...genreState.byId.values()].find((x) => x.name.toLowerCase() === as.toLowerCase()) : undefined
    onsettled(r.step, g && r.step ? [{ id: g.id, name: g.name, was: was.get(g.id)?.tracks ?? 0, now: g.tracks, gone: [], came: songs.slice(0, 12) }] : [])
  }
  async function playlist() {
    if (busy) return
    busy = true
    const made = await createPlaylist(called || `Like ${report?.songs[0]?.title ?? 'this'}`, { track_ids: songs.map((s) => s.id) })
    busy = false
    if (made) await settle(null)
  }
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !report}
  <Loading rows={5} />
{:else}
  <header>
    <h1>{report.taken ? `${report.songs.length} songs with this feeling` : 'Nothing had this feeling'}</h1>
    <p>{report.taken ? `You took ${report.taken} of the ${report.offered} songs you heard. Expect about the same share among those below.` : `None of ${report.offered} songs. Try another song that has it even more clearly.`}
      {#if report.taken && report.live.length}<span class="muted">Now they are in {report.live.map((g) => `${g.name} (${g.songs})`).join(', ')}.</span>{/if}</p>
  </header>
  {#if report.taken}
    <section aria-label="What it becomes" class="form">
      <label>Has it a word now? <input type="text" maxlength="100" placeholder="A name, or leave it" bind:value={name} /></label>
      <div class="inside">
        {#if known}<span class="muted">{known.name} exists already: the songs go there.</span>
        {:else if parent}<span>Inside <b>{parent.name}</b></span><button class="ghost icon" aria-label="Not inside {parent.name}" title="Not inside {parent.name}" onclick={() => (parent = null)}><X size={16} /></button>
        {:else}<GenrePicker label="Inside which genre?" placeholder="Inside which genre? (optional)" onpick={(g) => (parent = { id: g.id, name: g.name })} />{/if}
      </div>
    </section>
    <div class="lists">
      {@render list('You took', '', report.songs)}
      {#if report.more.length}{@render list('More like these', 'Only a guess from the sound. Listen, and tick where it fits.', report.more)}{/if}
    </div>
  {/if}
  <div class="decide">
    {#if report.taken}
      <button class="primary big" disabled={busy || !called || !songs.length} onclick={() => settle(called)}>{known ? `Add ${songs.length} songs to ${known.name}` : `Make it a genre with ${songs.length} songs`}</button>
      <button class="big" disabled={busy || !songs.length} onclick={playlist}>Make a playlist</button>
      <button class="big ghost" disabled={busy} onclick={() => settle(null)}>Leave it</button>
    {:else}<button class="primary big" disabled={busy} onclick={() => settle(null)}>Done</button>{/if}
  </div>
{/if}

{#snippet list(title: string, hint: string, some: Song[])}
  <section aria-label={title}>
    <h2>{title} <span class="num muted">{some.length}</span></h2>
    {#if hint}<p class="muted">{hint}</p>{/if}
    <ul>
      {#each some as s (s.id)}
        <li>
          <PlayCover trackId={s.id} seed={s.artist} size={40} name={titleOf(s)} on={player.track?.id === s.id && player.playing} onclick={() => hear(s)} />
          <div class="who"><b title={titleOf(s)}>{titleOf(s)}</b><span class="muted">{s.artist ?? 'Unknown artist'}</span></div>
          <label class="tick"><input type="checkbox" value={s.id} bind:group={use} aria-label="{titleOf(s)} belongs to it" /></label>
        </li>
      {/each}
    </ul>
  </section>
{/snippet}

<style>
  h1 {
    margin: 0;
    font-size: var(--t-6);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  p {
    margin: var(--s-3) 0 0;
  }
  .form,
  .lists {
    display: grid;
    grid-template-columns: 1fr 1fr;
    align-items: end;
    gap: var(--s-7);
  }
  .lists {
    align-items: start;
  }
  .form > label {
    display: grid;
    gap: var(--s-3);
    font-weight: 600;
  }
  .inside {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
  }
  ul {
    margin: var(--s-3) 0 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) 0;
    border-top: 1px solid var(--border);
  }
  .who {
    flex: 1;
    display: grid;
    min-width: 0;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tick {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
  }
  .decide {
    position: sticky;
    bottom: calc(-1 * var(--s-8)); /* over the page's own space below */
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: calc(-1 * var(--s-8));
    padding: var(--s-5) 0;
    border-top: 1px solid var(--border);
    background: var(--bg);
    box-shadow: var(--shadow);
  }
</style>
