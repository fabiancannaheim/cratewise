<script lang="ts">
  // The end of "Two things in here?" (D-139): the two sides to hear again, more songs that would go there if Cratewise hears the
  // border too, and names, if you have any. Nothing has happened yet.
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { LONGEST_NAME, likeName, titleOf, type Game, type Moved, type Song, type SplitReport } from '../../lib/games'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'

  let { game, hear, onsettled }: { game: Game; hear: (s: Song) => void; onsettled: (step: number, moved: Moved[]) => void } = $props()

  let report = $state.raw<SplitReport | null>(null)
  let names = $state(['', ''])
  let more = $state<number[][]>([[], []])
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    error = null
    try {
      report = await api.get<SplitReport>(`/api/games/${game.id}/proposal`)
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const WORDS = $derived<Record<SplitReport['verdict'], [string, string]>>({
    same: [`To you, ${game.name} is one thing`, 'No pair differed in the way you mean. Your answer is kept.'],
    few: ['Too few answers to say', 'It takes two songs on each side, and six together. What you sorted can still become a genre.'],
    heard: ['There are two things in here, and Cratewise hears them too', `It would have sorted ${report?.right} of your ${report?.answers} songs the same way. So it can suggest where others belong.`],
    unheard: ['You hear a border that Cratewise doesn’t', `It would have sorted only ${report?.right} of your ${report?.answers} songs the same way. So it suggests nothing more; what you sorted counts.`],
  })
  const like = (n: number) => likeName(report?.sides[n].songs[0]?.title ?? '')
  const named = $derived(names.map((n) => n.trim()))
  const short = (n: string) => (n.length > 28 ? `${n.slice(0, 27).trimEnd()}…` : n)
  const fresh = $derived(named.filter(Boolean).length)
  const songsOf = (n: number) => [...report!.sides[n].songs, ...report!.sides[n].more.filter((s) => more[n].includes(s.id)), ...report!.both]

  async function settle(nothing = false) {
    if (busy || !report) return
    busy = true
    const was = new Map(genreState.byId)
    const sides = nothing || !report.sides.length ? [{ name: null, songs: [] }, { name: null, songs: [] }] : [0, 1].map((n) => ({ name: named[n] || null, songs: songsOf(n).map((s) => s.id) }))
    const r = await genreChange(() => api.post<{ step: number }>(`/api/games/${game.id}/split`, { sides }))
    busy = false
    if (!r) return
    const nodes = [...genreState.byId.values()]
    const moved = [0, 1].flatMap((n): Moved[] => {
      const g = named[n] ? nodes.find((x) => x.name === named[n]) : genreState.byId.get(game.genre_id!)
      return g && r.step ? [{ id: g.id, name: g.name, was: was.get(g.id)?.tracks ?? 0, now: g.tracks, gone: [], came: songsOf(n).slice(0, 12) }] : []
    })
    onsettled(r.step, moved.filter((m, i) => moved.findIndex((x) => x.id === m.id) === i))
  }
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !report}
  <Loading rows={5} />
{:else}
  <header>
    <h1>{WORDS[report.verdict][0]}</h1>
    <p>{WORDS[report.verdict][1]}</p>
  </header>
  {#if report.sides.length}
    <div class="sides">
      {#each report.sides as s, n (n)}
        <section aria-label={like(n)} style:--c="var(--series-{n + 1})">
          <label>What would you call this? <input type="text" maxlength={LONGEST_NAME} placeholder="No name: stays just {game.name}" bind:value={names[n]} /></label>
          <button class={['suggest', { taken: named[n] }]} onclick={() => (names[n] = like(n))}><span class="muted">No word yet? Use</span> {like(n)}</button>
          <h2>You put here <span class="num muted">{s.songs.length}</span></h2>
          <ul>{#each s.songs as x (x.id)}<li>{@render song(x)}</li>{/each}</ul>
          {#if s.more.length}
            <div class="head"><h2>Would go here too <span class="num muted">{s.more.length}</span></h2>
              <button onclick={() => (more[n] = more[n].length === s.more.length ? [] : s.more.map((x) => x.id))}>{more[n].length === s.more.length ? 'Take none' : `Take all ${s.more.length}`}</button></div>
            <p class="muted">Only a guess from the sound. Listen, and tick where you agree.</p>
            <ul class="long">{#each s.more as x (x.id)}<li>{@render song(x)}<label class="tick"><input type="checkbox" value={x.id} bind:group={more[n]} aria-label="{titleOf(x)} belongs here" /></label></li>{/each}</ul>
          {/if}
        </section>
      {/each}
    </div>
    {#if report.both.length}<p class="muted">You said both: {report.both.map(titleOf).join(', ')}. Such a song gets both names.</p>{/if}
  {/if}
  <div class="decide">
    {#if report.sides.length}
      <button class="primary big" disabled={busy || !fresh} onclick={() => settle()}>{fresh === 2 ? `Make both genres inside ${game.name}` : fresh ? `Make “${short(named.find(Boolean)!)}” inside ${game.name}` : 'Make a genre'}</button>
      <button class="big ghost" disabled={busy} onclick={() => settle(true)}>Leave everything as it is</button>
      {#if fresh < 2}<span class="muted">{fresh ? `The other side stays just ${game.name}.` : `Name at least one side to make it a genre inside ${game.name}.`}</span>{/if}
    {:else}<button class="primary big" disabled={busy} onclick={() => settle(true)}>Done</button>{/if}
  </div>
{/if}

{#snippet song(x: Song)}
  <PlayCover trackId={x.id} seed={x.artist} size={40} name={titleOf(x)} on={player.track?.id === x.id && player.playing} onclick={() => hear(x)} />
  <div class="who"><b title={titleOf(x)}>{titleOf(x)}</b><span class="muted">{x.artist ?? 'Unknown artist'}</span></div>
{/snippet}

<style>
  h1 {
    margin: 0;
    font-size: var(--t-6);
    text-wrap: balance;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  p {
    margin: var(--s-3) 0 0;
  }
  .sides {
    display: grid;
    grid-template-columns: 1fr 1fr;
    align-items: start;
    gap: var(--s-7);
  }
  section {
    display: grid;
    gap: var(--s-4);
    min-width: 0;
    padding-top: var(--s-5);
    border-top: 2px solid var(--c);
  }
  section > label {
    display: grid;
    gap: var(--s-3);
    font-weight: 600;
  }
  /* Keeps its place, so that both sides stay level. */
  .taken {
    visibility: hidden;
  }
  .suggest {
    justify-self: start;
    overflow: hidden;
    max-width: 100%;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4);
    margin-top: var(--s-5);
  }
  ul {
    margin: 0;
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
