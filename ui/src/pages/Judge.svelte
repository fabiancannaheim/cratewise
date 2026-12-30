<script lang="ts">
  // "Your ear" (D-135): the one place where Cratewise asks. Sorted by why one answers; on top the one thing that helps
  // most right now. The other pages show things, and lead here.
  import { ArrowRight, Ear, ListChecks, Ruler, Shapes } from '@lucide/svelte'
  import type { Component } from 'svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { counts, refreshCounts } from '../lib/counts.svelte'
  import { plural } from '../lib/format'
  import type { Place } from '../lib/games'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { loadSources, sources } from '../lib/sources.svelte'
  import { toast } from '../lib/toast.svelte'
  import Artwork from '../components/Artwork.svelte'
  import Loading from '../components/Loading.svelte'

  type Scale = { key: string; name: string; answers: number; used: boolean }
  let ears = $state.raw<Scale[] | null>(null)
  let measured = $state.raw<{ total: number; done: number } | null>(null)
  let changed = $state(0) // answers that contradict each other (D-119)
  let places = $state.raw<Place[]>([])
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    error = null
    try {
      ;[ears, measured] = await Promise.all([
        api.get<Scale[]>('/api/ear'), api.get<{ total: number; done: number }>('/api/yardstick'), loadSources(), refreshCounts(), loadGenres(),
      ])
      if (sources.error) error = sources.error
      // These take a moment, and the page doesn't wait for them.
      void api.get<{ places: Place[] }>('/api/games').then((r) => (places = r.places), () => {})
      void api.get<{ questions: unknown[] }>('/api/views').then((r) => (changed = r.questions.length), () => {})
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const answers = $derived(ears?.reduce((n, s) => n + s.answers, 0) ?? 0)
  const taught = $derived(ears?.filter((s) => s.used).length ?? 0)
  const vague = $derived(sources.bags?.vague ?? null)
  const vagueName = $derived(genreState.tree?.nodes.find((n) => n.id === vague?.id)?.name ?? '')

  async function sort() {
    busy = true
    try {
      const { id } = await api.post<{ id: number }>('/api/games', { kind: 'home', genre_id: vague!.id })
      navigate('games', { id: String(id) })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    busy = false
  }
  const covers = $derived((places.find((p) => p.kind === 'home' && p.genre_id === vague?.id) ?? places[0])?.covers ?? [])
  type Best = { title: string; why: string; action: string; go: () => void }
  const best = $derived.by((): Best => {
    const b = sources.bags
    if (b && !b.bags && b.songs - b.none >= 50) return { title: 'Pack your music into bags', why: 'Your own top-level genres. Everything else about genres gets better with them. About ten minutes.', action: 'Pack my music', go: () => navigate('bags') }
    if (vague && vague.songs >= 30 && vagueName) return { title: `${plural(vague.songs, 'song')} are only “${vagueName}”`, why: 'Say for a few of them where they live, and Cratewise suggests a place for the rest. About four minutes.', action: 'Sort them by ear', go: sort }
    if (counts.review) return { title: `${plural(counts.review, 'question')} about your songs`, why: 'Cratewise found something but isn’t sure. One answer often settles many songs.', action: 'Answer', go: () => navigate('review') }
    return { title: 'Teach Cratewise what you call groovy', why: 'Two songs, which one is groovier? No outside model knows that as well as you.', action: 'Compare songs', go: () => navigate('ear', { for: 'groovy' }) }
  })
</script>

{#snippet part(icon: Component<{ size?: number; strokeWidth?: number }>, name: string, text: string, state: string, to: string, more: { label: string; to: string }[])}
  {@const Icon = icon}
  <li>
    <h2><Icon size={22} strokeWidth={1.7} /> <a href={to}>{name}</a></h2>
    <p>{text}</p>
    <p class="state num">{state}</p>
    {#each more as m (m.label)}<a class="more" href={m.to}>{m.label} <ArrowRight size={15} /></a>{/each}
  </li>
{/snippet}

<div class="page">
  {#if error || !ears || !measured}
    <h1>Your ear</h1>
    <Loading {error} onretry={load} rows={5} />
  {:else}
    <section class="best" aria-label="What helps most right now">
      <div>
        <h1>Your ear</h1>
        <h2>{best.title}</h2>
        <p>{best.why}</p>
        <button class="primary big" disabled={busy} onclick={best.go}>{best.action} <ArrowRight size={18} /></button>
      </div>
      <div class="covers" aria-hidden="true">{#if covers.length === 4}{#each covers as c (c)}<Artwork trackId={c} size="fill" radius="var(--radius)" />{/each}{/if}</div>
    </section>
    <ul>
      {@render part(ListChecks, 'Answer', 'Cratewise isn’t sure about certain songs and asks you.', counts.review ? `${plural(counts.review, 'question')} waiting` : 'Nothing waiting', href('review'), [...(changed ? [{ label: `${plural(changed, 'pair')}: did your view change?`, to: href('views') }] : []), { label: counts.review ? 'Start answering' : 'Look at the page', to: href('review') }])}
      {@render part(Shapes, 'Shape', 'You decide what your genres are, with a few minutes of listening.', sources.bags?.bags ? `Packed into ${plural(sources.bags.bags, 'bag')}` : 'Not packed yet', href('games'), [{ label: sources.bags?.bags ? 'Pack again' : 'Pack your music', to: href('bags') }])}
      {@render part(Ear, 'Teach', 'Two songs: which is darker, groovier, more peak time? Cratewise learns your taste.', answers ? `${plural(answers, 'answer')}${taught ? `, ${taught} in use` : ''}` : 'Not started', href('ear'), [{ label: 'Start with “Groovy”', to: href('ear', { for: 'groovy' }) }])}
      {@render part(Ruler, 'Test', 'Say the genre of 200 songs by ear, and see how well Cratewise does. Only if you’re curious.', measured.total && measured.done >= measured.total ? 'Done' : measured.done ? `${measured.done} of ${measured.total} songs` : 'Not started', href('yardstick'), [{ label: measured.total && measured.done >= measured.total ? 'See your result' : measured.done ? 'Go on' : 'Take the test', to: href('yardstick') }])}
    </ul>
    <p class="muted">Every answer is saved at once and can be undone. Your music files stay as they are.</p>
  {/if}
</div>

<style>
  h1 {
    margin: 0 0 var(--s-6);
    font-size: var(--t-3);
    font-weight: 600;
    color: var(--muted);
  }
  .best {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 300px);
    align-items: center;
    gap: var(--s-8);
    padding: var(--s-6) 0 var(--s-8);
  }
  .covers {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-4);
    aspect-ratio: 1;
  }
  .best h2 {
    max-width: 22ch;
    margin: 0;
    font-size: var(--t-7);
    line-height: 1.1;
  }
  .best p {
    max-width: 56ch;
    margin: var(--s-5) 0 var(--s-7);
    font-size: var(--t-4);
    color: var(--muted);
  }
  ul {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: var(--s-6);
    margin: 0 0 var(--s-6);
    padding: 0;
    list-style: none;
  }
  li {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--s-3);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  li h2 {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin: 0;
    font-size: var(--t-4);
    color: var(--accent);
  }
  li h2 a {
    display: inline-flex;
    align-items: center;
    min-height: var(--control);
    color: var(--text);
    text-decoration: none;
  }
  /* The whole card leads there; its own links lie on top. */
  li h2 a::after { content: ''; position: absolute; inset: 0; border-radius: var(--radius-lg); }
  li:hover { background: var(--surface-2); }
  li p { margin: 0; color: var(--muted); }
  li .state { margin-top: auto; padding-top: var(--s-4); color: var(--text); }
  .more {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
    text-decoration: none;
    font-weight: 600;
    color: var(--accent);
  }
  .more:hover { text-decoration: underline; }
  @media (max-width: 1200px) {
    ul { grid-template-columns: 1fr 1fr; }
  }
</style>
