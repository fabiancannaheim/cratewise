<script lang="ts">
  // The end of "Collect the vibe" (D-140): what you collected, more like it, and what it becomes: a genre, a playlist, or nothing.
  import { onMount } from 'svelte'
  import { X } from '@lucide/svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { createPlaylist } from '../../lib/playlists'
  import { LONGEST_NAME, likeName, titleOf, type Game, type Moved, type Song, type VibeReport } from '../../lib/games'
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

  const chance = $derived.by(() => {
    if (!report?.taken) return ''
    const n = Math.round(report.offered / report.taken)
    return n < 2 ? 'Most of these will probably fit.' : `About one in ${n} of these will probably fit.`
  })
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
    const made = await createPlaylist(called || likeName(report?.songs[0]?.title ?? 'this'), { track_ids: songs.map((s) => s.id) })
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
    <p>{report.taken ? `The song you started from, and ${report.taken} of the ${report.offered} you heard. Nothing has changed yet.` : `None of ${report.offered} songs. Try another song that has it even more clearly.`}</p>
  </header>
  {#if report.taken}
    <div class="lists">
      {@render list('Collected', '', report.songs)}
      {#if report.more.length}{@render list('More like these', `${chance} Listen, and tick where it does.`, report.more)}{/if}
    </div>
  {/if}
  <div class="decide">
    {#if report.taken}
      <label class="name">Has it a word now? <input type="text" maxlength={LONGEST_NAME} placeholder="Name it to make a genre" bind:value={name} /></label>
      <div class="name">
        <span>{known ? 'That genre exists' : 'Put it under'}</span>
        <div class="inside">
          {#if known}<span class="muted">The songs join {known.name}.</span>
          {:else if parent}<b>{parent.name}</b><button class="ghost icon" aria-label="Not under {parent.name}" title="Not under {parent.name}" onclick={() => (parent = null)}><X size={16} /></button>
          {:else}<GenrePicker label="Put it under" placeholder="Any genre, or none" onpick={(g) => (parent = { id: g.id, name: g.name })} />{/if}
        </div>
      </div>
      <button class="primary big" disabled={busy || !called || !songs.length} onclick={() => settle(called)}>{known ? `Add ${songs.length} songs` : `Make a genre of ${songs.length}`}</button>
      <button class={['big', { primary: !called }]} disabled={busy || !songs.length} onclick={playlist}>Make a playlist of {songs.length}</button>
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
        <li class={{ sounds: player.track?.id === s.id }}>
          <PlayCover trackId={s.id} seed={s.artist} size={40} always name={titleOf(s)} on={player.track?.id === s.id && player.playing} onclick={() => hear(s)} />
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
  .lists {
    display: grid;
    grid-template-columns: 1fr 1fr;
    align-items: start;
    gap: var(--s-7);
  }
  .name {
    display: grid;
    gap: var(--s-2);
    width: 220px;
    font-size: var(--t-2);
  }
  .sounds b {
    color: var(--accent);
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
    align-items: end;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-bottom: calc(-1 * var(--s-8));
    padding: var(--s-5) 0;
    border-top: 1px solid var(--border);
    background: var(--bg);
    box-shadow: var(--shadow);
  }
</style>
