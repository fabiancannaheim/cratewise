<script lang="ts">
  // The end of "Can you tell them apart?" (D-131): what the ear says about the border between two genres, which song was which,
  // and what could follow. Nothing has happened yet.
  import { Check, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange, genreState } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { navigate } from '../../lib/router.svelte'
  import { titleOf, type CheckItem, type CheckReport, type Game, type Moved, type Song } from '../../lib/games'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'

  let { game, hear, onsettled }: { game: Game; hear: (s: Song) => void; onsettled: (step: number, moved: Moved[]) => void } = $props()

  let report = $state.raw<CheckReport | null>(null)
  let use = $state<number[]>([])
  let noted = $state(false)
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    error = null
    try {
      report = await api.get<CheckReport>(`/api/games/${game.id}/proposal`)
      // A song told right is confirmed. One put on the other side may be a slip of the ear: it waits for a yes.
      use = report.items.filter((i) => i.do === 'stay').map((i) => i.song.id)
      // It is over: the song that still plays gets its name back.
      const now = report.items.find((i) => i.song.id === player.track?.id)
      if (now && player.track) player.track = { ...player.track, ...now.song }
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const [a, b] = $derived(report?.sides ?? [])
  const WORDS = $derived<Record<CheckReport['verdict'], [string, string]>>({
    clear: ['You can tell them apart', `To your ear, ${a?.name} and ${b?.name} are two genres.`],
    partly: ['Mostly, but not always', 'The border is blurry. Listen again to the songs you put on the other side.'],
    same: ['They sound much the same to you', 'Guessing gets about half right. Maybe they are one genre for you, or some songs lie in the wrong one.'],
    few: ['Too few answers to say', 'Six songs are the least for a hint.'],
  })
  const nameOf = (id: number) => report?.sides.find((s) => s.id === id)?.name ?? ''
  const other = (id: number) => report?.sides.find((s) => s.id !== id)?.name ?? ''
  const saidWords = (i: CheckItem) =>
    i.do === 'unsure' ? 'You couldn’t tell' : i.do === 'out' ? 'You said: neither' : i.do === 'stay' ? 'Right' : i.said.length > 1 ? 'You said: both' : `You said ${nameOf(i.said[0])}`
  const effect = (i: CheckItem) =>
    i.do === 'stay' ? `Stays in ${nameOf(i.from)}, by your word` : i.do === 'out' ? `Take it out of ${nameOf(i.from)}` : i.said.length > 1 ? 'Put it between the two' : `Move it to ${other(i.from)}`

  async function settle(ids: number[]) {
    if (busy || !report) return
    busy = true
    const was = new Map(genreState.byId)
    const items = report.items.filter((i) => ids.includes(i.song.id))
    const r = await genreChange(() => api.post<{ step: number }>(`/api/games/${game.id}/settle`, { songs: items.map((i) => ({ song: i.song.id, do: i.do })) }))
    busy = false
    if (!r) return
    onsettled(r.step, report.sides.map((s) => ({
      id: s.id, name: s.name, was: was.get(s.id)?.tracks ?? 0, now: genreState.byId.get(s.id)?.tracks ?? 0,
      gone: items.filter((i) => i.from === s.id && (i.do === 'out' || (i.do === 'live' && !i.said.includes(s.id)))).map((i) => i.song),
      came: items.filter((i) => i.said.includes(s.id)).map((i) => i.song),
    })))
  }
  async function merge(from: number, into: number) {
    if (busy) return
    busy = true
    const r = await genreChange(() => api.post<{ step: number }>(`/api/genres/${from}/merge`, { into }), `${nameOf(from)} is now part of ${nameOf(into)}.`)
    busy = false
    if (r) navigate('genres', { g: String(into) })
  }
  const note = async () => {
    if (await genreChange(() => api.put(`/api/genres/${a.id}/links`, { other: b.id, kind: 'confused' }), `Noted: ${a.name} is often confused with ${b.name}.`)) noted = true
  }
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !report}
  <Loading rows={5} />
{:else}
  <header>
    <h1>{WORDS[report.verdict][0]}</h1>
    <p>{#if report.answers}<b class="num">{report.right} of {report.answers} right.</b>{/if} {WORDS[report.verdict][1]} <span class="muted">Ten songs are a hint, not a proof.</span></p>
  </header>
  {#if report.verdict === 'same' || report.verdict === 'partly'}
    <section class="next">
      <h2>What you could do</h2>
      <div class="acts">
        {#if report.verdict === 'same'}
          <button disabled={busy} onclick={() => merge(a.id, b.id)}>Make it one genre: {b.name}</button>
          <button disabled={busy} onclick={() => merge(b.id, a.id)}>Make it one genre: {a.name}</button>
        {/if}
        <button disabled={busy || noted} onclick={note}>{noted ? 'Noted' : 'Keep both, note that they are easily confused'}</button>
      </div>
    </section>
  {/if}
  <div class="sides">
    {#each report.sides as s (s.id)}
      <section aria-label="Songs from {s.name}">
        <h2>From {s.name} <span class="num muted">{s.right} of {s.heard} right</span></h2>
        <ul>
          {#each report.items.filter((i) => i.from === s.id) as i (i.song.id)}
            <li>
              <PlayCover trackId={i.song.id} seed={i.song.artist} size={48} name={i.song.title} on={player.track?.id === i.song.id && player.playing} onclick={() => hear(i.song)} />
              <div class="who"><b title={titleOf(i.song)}>{titleOf(i.song)}</b><span class="muted">{i.song.artist ?? 'Unknown artist'}</span></div>
              <span class={['said', { right: i.do === 'stay' }]}>{#if i.do === 'stay'}<Check size={16} />{:else}<X size={16} />{/if} {saidWords(i)}</span>
              {#if i.do !== 'unsure'}<label><input type="checkbox" value={i.song.id} bind:group={use} /> {effect(i)}</label>{:else}<span class="muted">Stays as it is</span>{/if}
            </li>
          {/each}
        </ul>
      </section>
    {/each}
  </div>
  <div class="decide">
    <button class="primary big" disabled={busy || !use.length} onclick={() => settle(use)}>Use {use.length} {use.length === 1 ? 'answer' : 'answers'}</button>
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
    margin: var(--s-3) 0 0;
  }
  .sides {
    display: grid;
    gap: var(--s-7);
  }
  ul {
    margin: var(--s-3) 0 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) 200px 300px;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) 0;
    border-top: 1px solid var(--border);
  }
  .who {
    display: grid;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .said,
  label {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: 36px;
  }
  .said.right {
    color: var(--ok);
  }
  .acts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-4);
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
