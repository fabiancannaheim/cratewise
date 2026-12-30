<script lang="ts">
  // How good are the attributes (D-136)? For each: where it comes from, for how many songs it is known, whether it hears
  // what the user hears, and songs from both ends to judge it by ear.
  import { ArrowLeft, ChevronDown, Ear, Check } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { plural } from '../lib/format'
  import type { Song } from '../lib/games'
  import { fromList, play, player, toggle } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import PlayCover from '../components/PlayCover.svelte'

  type Attribute = {
    key: string; name: string; low: string; high: string; group: string; origin: 'measured' | 'model' | 'tags' | 'ear'; known: number; held: boolean
    scale: string | null; agree: { right: number; of: number } | null; follows: { key: string; name: string; r: number } | null
  }
  type Ends = { low: Song[]; high: Song[] }
  let data = $state.raw<{ songs: number; enough: number; attributes: Attribute[] } | null>(null)
  let error = $state<string | null>(null)
  let open = $state<string | null>(null)
  let ends = $state<Record<string, Ends | string>>({})

  async function load() {
    error = null
    try {
      data = await api.get('/api/tracks/attributes')
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)

  const GROUPS: [string, string][] = [
    ['ear', 'Learned from you'], ['feel', 'Mood and feeling'], ['sound', 'Sound'], ['groove', 'Groove'], ['bass', 'Bass and kick'], ['course', 'How a song unfolds'], ['facts', 'Basics'],
  ]
  const ORIGIN = { measured: 'Measured in the audio', model: 'Guessed by a model', tags: 'From your files and the internet', ear: 'Learned from your answers' }
  const groups = $derived([
    ...GROUPS.map(([key, name]) => ({ key, name, note: '', all: data?.attributes.filter((a) => a.group === key && !a.held) ?? [] })),
    { key: 'held', name: 'Held back', note: 'These don’t measure what their name says, so the library and the pictures don’t offer them. Your answers can replace them.', all: data?.attributes.filter((a) => a.held) ?? [] },
  ].filter((g) => g.all.length))
  /** Said once above the group when it is true for all of it. */
  const common = (all: Attribute[]) => (all.length > 1 && all.every((a) => a.origin === all[0].origin) ? all[0].origin : null)
  const count = (o: Attribute['origin']) => data?.attributes.filter((a) => a.origin === o && !a.held).length ?? 0

  async function toggleEnds(a: Attribute) {
    open = open === a.key ? null : a.key
    if (open && typeof ends[a.key] !== 'object') {
      delete ends[a.key]
      try {
        ends[a.key] = await api.get<Ends>(`/api/tracks/attributes/${a.key}`)
      } catch (e) {
        ends[a.key] = errorText(e)
      }
    }
  }
  const hear = (s: Song, all: Song[]) => (player.track?.id === s.id ? toggle() : play(s, { startAt: s.start_s, list: fromList(all) }))
</script>

{#snippet row(word: string, songs: Song[])}
  <div class="end">
    <p><span class="muted">Towards</span> <b>“{word}”</b></p>
    <ul>
      {#each songs as s (s.id)}
        <li>
          <PlayCover trackId={s.has_artwork ? s.id : null} seed={s.artist} size={56} always name={s.title} on={player.track?.id === s.id && player.playing} onclick={() => hear(s, songs)} />
          <span class="text"><span class="clip" title={s.title}>{s.title}</span><span class="clip muted small">{s.artist ?? 'Unknown artist'}</span></span>
        </li>
      {/each}
    </ul>
  </div>
{/snippet}

<div class="page">
  <a class="back" href={href('info')}><ArrowLeft size={16} /> Song info</a>
  <PageHeader title="How good are the attributes?" subtitle="Open one and hear the songs from both ends: is it true? {data ? `${count('measured')} are measured in the audio, ${count('model')} are guesses of a sound model.` : ''}" />
  {#if error || !data}
    <Loading {error} onretry={load} rows={8} />
  {:else}
    {#each groups as g (g.key)}
      <section aria-labelledby="g-{g.key}">
        <h2 id="g-{g.key}">{g.name}{#if common(g.all)}{' '}<span class="muted from">{ORIGIN[common(g.all)!]}</span>{/if}</h2>
        {#if g.note}<p class="muted note">{g.note}</p>{/if}
        <ul class="list">
          {#each g.all as a (a.key)}
            {@const found = ends[a.key]}
            <li class={{ open: open === a.key }}>
              <div class="line">
                <div class="name">
                  <h3>{a.name}</h3>
                  <span class="muted small">{a.low} <span aria-hidden="true">↔</span><span class="sr-only">to</span> {a.high}</span>
                </div>
                <div class="facts small">
                  {#if !common(g.all)}<span>{ORIGIN[a.origin]}</span>{/if}
                  <span class="muted num">{a.known === data.songs ? '' : a.known ? `${a.known.toLocaleString()} of ${plural(data.songs, 'song')}` : 'No songs yet'}</span>
                </div>
                <div class="ear small">
                  {#if a.agree && a.agree.of >= data.enough}
                    <b class="num checked"><Check size={15} /> {Math.round((100 * a.agree.right) / a.agree.of)} % as you hear it</b>
                    <span class="muted num">{a.agree.right} of {a.agree.of} pairs. A coin gets 50 %</span>
                  {:else if a.origin === 'ear'}
                    <a href={href('ear', { for: a.scale! })}>See how well it learned</a>
                  {:else if a.scale}
                    <span class="muted num">{a.agree?.of ? `${a.agree.of} of ${data.enough} answers` : 'Not checked yet'}</span>
                  {/if}
                  {#if a.follows}<span class="muted">Nearly the same as {a.follows.name}{a.follows.r < 0 ? ', the other way round' : ''}</span>{/if}
                </div>
                {#if a.scale && a.origin !== 'ear'}<a class="button" href={href('ear', { for: a.scale })} aria-label="Test it by ear: {a.name}"><Ear size={15} /> Test it by ear</a>{:else}<span></span>{/if}
                <button aria-expanded={open === a.key} aria-label="Hear both ends of {a.name}" disabled={a.known < 2} onclick={() => toggleEnds(a)}>Hear both ends <ChevronDown size={16} /></button>
              </div>
              {#if open === a.key}
                {#if typeof found === 'object'}
                  <div class="ends">{@render row(a.low, found.low)}{@render row(a.high, found.high)}</div>
                {:else}<Loading error={found ?? null} onretry={() => { open = null; void toggleEnds(a) }} rows={2} />{/if}
              {/if}
            </li>
          {/each}
        </ul>
      </section>
    {/each}
  {/if}
</div>

<style>
  .small { font-size: var(--t-2); }
  .back {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
    color: var(--muted);
    text-decoration: none;
  }
  section { margin-bottom: var(--s-8); }
  h2 { margin: 0 0 var(--s-4); font-size: var(--t-4); }
  h3 { margin: 0; font-size: var(--t-3); }
  .note { margin: 0 0 var(--s-4); max-width: 72ch; }
  ul { margin: 0; padding: 0; list-style: none; }
  .list {
    border-radius: var(--radius-lg);
    background: var(--surface);
    overflow: hidden;
  }
  .list > li + li { border-top: 1px solid var(--border); }
  .line {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1.2fr) auto auto;
    align-items: center;
    gap: var(--s-6);
    padding: var(--s-4) var(--s-6);
  }
  .line > div { display: grid; gap: var(--s-1); }
  .from { margin-left: var(--s-3); font-size: var(--t-2); font-weight: 400; }
  .checked { display: flex; align-items: center; gap: var(--s-2); }
  .ear a {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    width: fit-content;
  }
  .line button :global(svg) { transition: transform var(--fast) var(--ease); }
  .open .line button :global(svg) { transform: rotate(180deg); }
  .ends {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-7);
    padding: var(--s-3) var(--s-6) var(--s-6);
  }
  .end p { margin: 0 0 var(--s-3); }
  .end li {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-2) 0;
  }
  .text { display: grid; min-width: 0; }
</style>
