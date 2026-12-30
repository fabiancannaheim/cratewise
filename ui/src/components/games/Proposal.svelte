<script lang="ts">
  // The end of a game (D-120): what the answers come to, song by song, to hear and to change. Nothing has happened yet.
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { between, titleOf, type Do, type Game, type Item, type Moved, type Song } from '../../lib/games'
  import GenrePicker from '../GenrePicker.svelte'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'

  let { game, hear, onsettled }: {
    game: Game
    hear: (s: Song) => void
    onsettled: (step: number, moved: Moved[]) => void
  } = $props()

  /** `choice` null and no genres: this song stays as it is. */
  type Row = Item & { choice: Do | null; to: number[] }
  let rows = $state<Row[] | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)
  let ready = $state(false)
  const odd = $derived(game.kind === 'odd')

  async function load() {
    error = null
    try {
      const p = await api.get<{ items: Item[] }>(`/api/games/${game.id}/proposal`)
      // What was played is set as answered; what only sounds alike waits for a yes.
      rows = p.items.map((i) => ({
        ...i,
        genres: odd ? i.genres.toSorted((a, b) => a.name.localeCompare(b.name)) : i.genres,
        choice: i.heard ? i.do : null,
        to: odd || !i.heard ? [] : i.genres.slice(0, 2).map((g) => g.id),
      }))
    } catch (e) {
      error = errorText(e)
    }
  }
  // About a single song the answer is the decision. Only "none of these" still has something to choose.
  onMount(async () => {
    await load()
    if (game.single && rows?.length && rows.every((r) => r.to.length)) await settle(rows)
    ready = true
  })

  const groups = $derived.by(() => {
    const all = rows ?? []
    return [
      { title: odd ? `You said these don’t belong in ${game.name}` : game.single ? 'What you said about this song' : 'Where you said they live', hint: odd ? 'If you like, say where they live instead.' : game.single && game.genre_id !== null ? `${game.name} goes, unless you choose a finer kind of it.` : '', rows: all.filter((r) => r.heard && r.do !== 'stay') },
      { title: 'These sound much the same', hint: 'Only a guess from the sound. Listen, and choose where you agree. The others stay as they are.', rows: all.filter((r) => !r.heard) },
      { title: `Doubtful, but you said they belong in ${game.name}`, hint: 'This is remembered, and nobody asks again.', rows: all.filter((r) => r.heard && r.do === 'stay') },
    ].filter((g) => g.rows.length)
  })
  const ticked = $derived((rows ?? []).filter((r) => (odd ? r.choice : r.to.length || r.do === 'out')))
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
    if (odd && (!r.choice || r.choice === 'stay')) r.choice = 'out'
  }
  function agree(some: Row[]) {
    for (const r of some) {
      if (odd) r.choice ??= 'out'
      else if (!r.to.length) r.to = [r.genres[0].id]
    }
  }

  /** Still the two genres it was put between: the place between them counts. */
  const place = (r: Row) => (!odd && r.share && r.to.length === 2 && r.genres.slice(0, 2).every((g) => r.to.includes(g.id)) ? r.share : null)

  async function settle(songs: Row[]) {
    if (busy) return
    busy = true
    const was = new Map(genreState.byId)
    const about = new Set([...(game.genre_id === null ? [] : [game.genre_id]), ...songs.flatMap((r) => r.to)])
    const r = await genreChange(() =>
      api.post<{ step: number }>(`/api/games/${game.id}/settle`, {
        songs: songs.map((s) => ({ song: s.song.id, do: s.choice ?? s.do, genres: place(s) ? s.genres.slice(0, 2).map((g) => g.id) : s.to, share: place(s) })),
      }),
    )
    busy = false
    if (!r) return
    const left = (s: Row) => (odd ? s.choice === 'out' : true)
    onsettled(r.step, [...about].map((id) => ({
      id, name: named(id), was: was.get(id)?.tracks ?? 0, now: genreState.byId.get(id)?.tracks ?? 0,
      gone: id === game.genre_id ? songs.filter(left).map((s) => s.song) : [],
      came: songs.filter((s) => s.to.includes(id) || (odd && id === game.genre_id && !left(s))).map((s) => s.song),
    })))
  }
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !rows || (game.single && !ready)}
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
      <h2>{g.title} <span class="num muted">{g.rows.length}</span></h2>
      <div class="hint"><p class="muted">{g.hint}</p>{#if !g.rows[0].heard}<button onclick={() => agree(g.rows)}>Agree with all {g.rows.length}</button>{/if}</div>
      <ul>
        {#each g.rows as r (r.song.id)}
          {@const on = player.track?.id === r.song.id && player.playing}
          <li>
            <PlayCover trackId={r.song.id} seed={r.song.artist} size={48} name={r.song.title} {on} onclick={() => hear(r.song)} />
            <div class="who"><b title={titleOf(r.song)}>{titleOf(r.song)}</b><span class="muted">{r.song.artist ?? 'Unknown artist'}</span></div>
            {#if odd}
              <div class="seg" role="group" aria-label="{titleOf(r.song)}: does it belong in {game.name}?">
                {#each WAYS as [id, label] (id)}<button aria-pressed={r.choice === id} onclick={() => { r.choice = r.choice === id ? null : id; if (r.choice !== 'out' && r.choice !== 'borderline') r.to = [] }}>{label}</button>{/each}
              </div>
            {/if}
            <div class="to" role="group" aria-label="{titleOf(r.song)}: genres">
              {#if !odd || r.choice !== 'stay'}
                {#each r.genres as x (x.id)}<button class={{ chosen: r.to.includes(x.id) }} aria-pressed={r.to.includes(x.id)} onclick={() => toggleTo(r, x.id)}>{x.name}</button>{/each}
                {#if asking === r.song.id}<div class="own"><GenrePicker label="Another genre for {titleOf(r.song)}" placeholder="Another genre…" autofocus onpick={(g) => other(r, g)} /></div>
                {:else}<button class="ghost" onclick={() => (asking = r.song.id)}>Other…</button>{/if}
              {/if}
              {#if !odd && r.do === 'out' && !r.to.length}<span class="muted">not {game.name}</span>{/if}
              {#if !odd && r.do === 'borderline'}<span class="muted">only just</span>{/if}
              {#if place(r)}<span class="muted">{between(r.genres[0].name, r.genres[1].name, r.share!)}</span>{/if}
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/each}
  <div class="decide">
    <button class="primary big" disabled={busy || !ticked.length} onclick={() => settle(ticked)}>Change {ticked.length} {ticked.length === 1 ? 'song' : 'songs'}</button>
    <button class="big ghost" disabled={busy} onclick={() => settle([])}>Leave everything as it is</button>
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
  .hint {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4);
    min-height: 36px;
  }
  .to {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
    width: 40%;
  }
  .own {
    width: 200px;
  }
  .chosen {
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
    box-shadow: var(--shadow);
  }
</style>
