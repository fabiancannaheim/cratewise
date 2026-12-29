<script lang="ts">
  // The end of a game (D-120): what the answers come to, song by song, to hear and to change. Nothing has happened yet.
  import { Check } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { titleOf, type Do, type Game, type Item, type Song } from '../../lib/games'
  import GenrePicker from '../GenrePicker.svelte'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'

  let { game, hear, onsettled }: {
    game: Game
    hear: (s: Song) => void
    /** `moved`: genres and how many songs they have now and had before. */
    onsettled: (step: number, moved: { id: number; name: string; was: number; now: number }[]) => void
  } = $props()

  type Row = Item & { on: boolean; to: number[] }
  let rows = $state<Row[] | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)
  const odd = $derived(game.kind === 'odd')

  async function load() {
    error = null
    try {
      const p = await api.get<{ items: Item[] }>(`/api/games/${game.id}/proposal`)
      // What was played is ticked as answered; what only sounds alike waits for a yes.
      rows = p.items.map((i) => ({ ...i, on: i.heard, to: odd ? [] : i.genres.slice(0, i.heard ? 2 : 1).map((g) => g.id) }))
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const groups = $derived.by(() => {
    const all = rows ?? []
    return [
      { title: odd ? `You said these don’t belong in ${game.name}` : 'Where you said they live', hint: odd ? 'If you like, say where they live instead.' : '', rows: all.filter((r) => r.heard && r.do !== 'stay') },
      { title: 'These sound much the same', hint: 'Only a guess from the sound. Listen, and tick what you agree with.', rows: all.filter((r) => !r.heard) },
      { title: `Doubtful, but you said they belong in ${game.name}`, hint: 'Ticked, this is remembered, and nobody asks again.', rows: all.filter((r) => r.heard && r.do === 'stay') },
    ].filter((g) => g.rows.length)
  })
  const ticked = $derived((rows ?? []).filter((r) => r.on))
  const named = (id: number) => genreState.byId.get(id)?.name ?? ''
  const WAYS: [Do, string][] = [['out', 'Not this genre'], ['borderline', 'Only just'], ['stay', 'Belongs here']]
  let asking = $state<number | null>(null) // the song whose own genre is being typed
  function other(r: Row, g: { id: number; name: string }) {
    if (!r.genres.some((x) => x.id === g.id)) r.genres = [...r.genres, { id: g.id, name: g.name }]
    if (!r.to.includes(g.id)) toggleTo(r, g.id)
    asking = null
  }
  function toggleTo(r: Row, id: number) {
    r.to = r.to.includes(id) ? r.to.filter((x) => x !== id) : [...r.to, id].slice(-2)
    r.on = true
  }

  async function settle(songs: Row[]) {
    if (busy) return
    busy = true
    const was = new Map(genreState.byId)
    const about = new Set([...(game.genre_id === null ? [] : [game.genre_id]), ...songs.flatMap((r) => r.to)])
    const r = await genreChange(() =>
      api.post<{ step: number }>(`/api/games/${game.id}/settle`, {
        songs: songs.map((s) => ({ song: s.song.id, do: s.do, genres: s.to })),
      }),
    )
    busy = false
    if (r) onsettled(r.step, [...about].map((id) => ({ id, name: named(id), was: was.get(id)?.tracks ?? 0, now: genreState.byId.get(id)?.tracks ?? 0 })))
  }
  const ready = $derived(ticked.every((r) => odd || r.to.length))
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !rows}
  <Loading rows={5} />
{:else if !rows.length}
  <section class="none">
    <h1>Nothing to change</h1>
    <p>{odd ? `Your answers say that ${game.name} is fine as it is.` : 'There was no clear answer this time.'} They are kept.</p>
    <button class="primary big" disabled={busy} onclick={() => settle([])}>Done</button>
  </section>
{:else}
  <h1>What your answers come to</h1>
  <p class="muted lead">Nothing has changed yet. Listen again, change what you like, then decide.</p>
  {#each groups as g (g.title)}
    <section aria-label={g.title}>
      <h2>{g.title}</h2>
      {#if g.hint}<p class="muted">{g.hint}</p>{/if}
      <ul>
        {#each g.rows as r (r.song.id)}
          {@const on = player.track?.id === r.song.id && player.playing}
          <li class={{ off: !r.on }}>
            <button class={['tick', { on: r.on }]} role="checkbox" aria-checked={r.on} aria-label="Change {titleOf(r.song)}" onclick={() => (r.on = !r.on)}>{#if r.on}<Check size={18} />{/if}</button>
            <PlayCover trackId={r.song.id} seed={r.song.artist} size={48} name={r.song.title} {on} onclick={() => hear(r.song)} />
            <div class="who"><b title={titleOf(r.song)}>{titleOf(r.song)}</b><span class="muted">{r.song.artist ?? 'Unknown artist'}</span></div>
            {#if odd}
              <div class="seg" role="group" aria-label="{titleOf(r.song)}: does it belong in {game.name}?">
                {#each WAYS as [id, label] (id)}<button aria-pressed={r.do === id} onclick={() => { r.do = id; r.on = true; if (id === 'stay') r.to = [] }}>{label}</button>{/each}
              </div>
            {/if}
            <div class="to" role="group" aria-label="{titleOf(r.song)}: genres">
              {#if !odd || r.do !== 'stay'}
                {#each r.genres as x (x.id)}<button class={{ chosen: r.to.includes(x.id) }} aria-pressed={r.to.includes(x.id)} onclick={() => toggleTo(r, x.id)}>{x.name}</button>{/each}
                {#if asking === r.song.id}<div class="own"><GenrePicker label="Another genre for {titleOf(r.song)}" placeholder="Another genre…" autofocus onpick={(g) => other(r, g)} /></div>
                {:else}<button class="ghost" onclick={() => (asking = r.song.id)}>Other…</button>{/if}
              {/if}
              {#if !odd && r.do === 'borderline'}<span class="muted">only just</span>{/if}
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/each}
  <div class="decide">
    <button class="primary big" disabled={busy || !ticked.length || !ready} onclick={() => settle(ticked)}>Change {ticked.length} {ticked.length === 1 ? 'song' : 'songs'}</button>
    <button class="big ghost" disabled={busy} onclick={() => settle([])}>Leave everything as it is</button>
    {#if !ready}<span class="muted">A ticked song has no genre yet.</span>{/if}
  </div>
{/if}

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
    margin: 0;
  }
  .none {
    display: grid;
    justify-items: start;
    gap: var(--s-5);
  }
  section {
    display: grid;
    gap: var(--s-3);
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
    min-width: 160px;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .off b {
    color: var(--muted);
    font-weight: 500;
  }
  .to {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    width: 40%;
  }
  .own {
    width: 200px;
  }
  .tick {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    padding: 0;
    border: 1px solid var(--border-strong);
    background: none;
  }
  .tick.on,
  .chosen {
    border-color: var(--accent);
    background: var(--accent);
    color: var(--accent-text);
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
  }
</style>
