<script lang="ts">
  // Genres → Map → Compare (D-128): where my ears and the world's labels part ways. Something to discover, never to correct.
  import { onMount } from 'svelte'
  import { api, errorText, type Track } from '../lib/api'
  import type { Compared } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import EmptyState from './EmptyState.svelte'
  import Loading from './Loading.svelte'
  import SongRows from './SongRows.svelte'
  import TwoWorlds from './charts/TwoWorlds.svelte'

  let { colour }: { colour: (genre: number) => string } = $props()
  type Flow = Compared['flows'][number]
  const FIRST = 24
  let data = $state.raw<Compared | null>(null)
  let error = $state<string | null>(null)
  let all = $state(false)
  let flow = $state.raw<Flow | null>(null)
  let songs = $state.raw<Track[] | null>(null)

  async function load() {
    error = null
    try {
      data = await api.get<Compared>('/api/genres-compare')
      const now = data.flows.find((f) => f.mine.id === flow?.mine.id && f.world.id === flow?.world.id)
      if (now) await pick(now)
      else flow = songs = null
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    void load()
    window.addEventListener('cratewise:values-edited', load)
    return () => window.removeEventListener('cratewise:values-edited', load)
  })
  async function pick(f: Flow) {
    flow = f
    try {
      const found = await api.get<Track[]>('/api/genres-compare/songs', { mine: f.mine.id, world: f.world.id })
      if (flow === f) songs = found
    } catch (e) {
      error = errorText(e)
    }
  }

  const count = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'song' : 'songs'}`
  const judged = $derived(data ? data.same + data.close + data.different : 0)
  // The one thing worth telling: where most of one of my genres goes elsewhere.
  const telling = $derived.by(() => {
    const top = data?.flows.find((f) => f.kind === 'different' && f.songs > 1)
    if (!top) return null
    const of = data!.flows.filter((f) => f.mine.id === top.mine.id).reduce((n, f) => n + f.songs, 0)
    if (top.songs === of) return `What you call ${top.mine.name}, the world calls ${top.world.name}.`
    return `Of your ${of} ${top.mine.name} songs, the world calls ${top.songs} ${top.world.name}.`
  })
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !data}
  <Loading rows={8} />
{:else if !data.flows.length}
  <EmptyState title="Nothing to compare yet" text="Say of a few songs what they are to you. Then you see here where your ears and the labels part ways.">
    <a class="button primary" href={href('games')}>Play with your genres</a>
  </EmptyState>
{:else}
  <div class="head">
    <h2>{telling ?? `You and the world agree on ${data.same} of ${judged} songs.`}</h2>
    <p class="muted">
      {data.same} the same, {data.close} finer or wider, {data.different} something else.{#if data.only_mine}{' '}For {count(data.only_mine)} there is only your word.{/if}
      Neither side is wrong: labels sell and find music, your words are how you hear it.
    </p>
  </div>
  <div class="sides muted" aria-hidden="true"><span>My ears</span><span>The world</span></div>
  <TwoWorlds flows={all ? data.flows : data.flows.slice(0, FIRST)} {colour} picked={flow && `${flow.mine.id}-${flow.world.id}`} onpick={pick} />
  {#if data.flows.length > FIRST}<button class="ghost" aria-expanded={all} onclick={() => (all = !all)}>{all ? 'Only the biggest' : `Show ${data.flows.length - FIRST} smaller ones`}</button>{/if}
  {#if flow}
    <section aria-label="Songs of this ribbon">
      <h2>{flow.kind === 'same' ? `${flow.mine.name} for both` : `${flow.mine.name} to you, ${flow.world.name} to the world`} <span class="muted num">{count(flow.songs)}</span></h2>
      {#if songs}<SongRows {songs} label="Songs" note={(t) => t.genre_public ?? ''} />{:else}<Loading rows={3} />{/if}
    </section>
  {:else}<p class="muted">Click a ribbon to hear its songs.</p>{/if}
{/if}

<style>
  .head {
    max-width: 760px;
    margin-bottom: var(--s-6);
  }
  h2 {
    margin: 0;
    font-size: var(--t-5);
  }
  p {
    margin: var(--s-3) 0 0;
  }
  .sides {
    display: flex;
    justify-content: space-between;
    margin-bottom: var(--s-4);
  }
  .sides span {
    width: 180px;
  }
  .sides span:first-child {
    text-align: right;
  }
  section {
    margin-top: var(--s-7);
  }
  section h2 {
    margin-bottom: var(--s-5);
    font-size: var(--t-4);
  }
  section .num {
    font-weight: 400;
  }
</style>
