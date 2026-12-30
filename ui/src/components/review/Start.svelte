<script lang="ts">
  // What is waiting: by kind, how much, and one button to begin. Or all of it as a list.
  import { Check, List, Network, Play, Undo2, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import { date } from '../../lib/format'
  import { jobState } from '../../lib/jobs.svelte'
  import { asks, listen, minutes, playing, review, songName, songs, title, type Kind, type Question } from '../../lib/review.svelte'
  import { href } from '../../lib/router.svelte'
  import { toast } from '../../lib/toast.svelte'
  import Artwork from '../Artwork.svelte'
  import PlayIcon from '../PlayIcon.svelte'
  import Drafts from './Drafts.svelte'

  let { onstart, onyes }: { onstart: (only: Kind | null, first?: Question) => void; onyes: (q: Question, yes: boolean) => void } = $props()

  const KINDS: { kind: Kind; name: string; text: string }[] = [
    { kind: 'genre', name: 'Genres', text: 'Songs that seem to belong to a genre' },
    { kind: 'detail', name: 'Details', text: 'Label, year, album or title, found elsewhere' },
    { kind: 'recording', name: 'Which recording?', text: 'Several recordings fit the same file' },
  ]
  const STEP = 100

  let list = $state(false)
  let changed = $state(0) // answers that contradict each other (D-119); takes a moment, nothing waits for it
  onMount(() => void api.get<{ questions: unknown[] }>('/api/views').then((r) => (changed = r.questions.length), () => {}))
  let shown = $state(STEP)
  const open = $derived(review.questions)
  const total = $derived(open.reduce((n, q) => n + q.ids.length, 0))
  const kinds = $derived(
    KINDS.map((k) => {
      const qs = open.filter((q) => q.kind === k.kind)
      return { ...k, qs, n: qs.reduce((n, q) => n + q.ids.length, 0), covers: [...new Set(qs.flatMap((q) => q.ids.slice(0, 5)))].slice(0, 5) }
    }).filter((k) => k.qs.length),
  )
  const suggesting = $derived(jobState.jobs.some((j) => j.kind === 'genre_hints' && ['queued', 'running'].includes(j.status)))

  async function suggest() {
    try {
      await api.post('/api/jobs', { kind: 'genre_hints', params: {} })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  // The list needs a first song of every row on the screen.
  $effect(() => {
    if (list) for (const q of open.slice(0, shown)) void review.need(q, q.ids.slice(0, 1))
  })
</script>

{#snippet hints()}
  <button class="ghost big" onclick={suggest} disabled={suggesting} title="Compare songs without a real genre with the rest of your library"><Network size={18} /> {suggesting ? 'Comparing…' : 'Suggest genres'}</button>
{/snippet}

<div class="start">
  {#if open.length}
    <h1>{open.length === 1 ? 'One question' : `${open.length.toLocaleString()} questions`}, {minutes(open.length)}</h1>
    <p class="lead">
      {#if total > open.length}One answer often settles many songs: these are for {songs(total)}.{/if}
      Your music files stay as they are, and every answer can be undone.
    </p>
    <div class="go">
      <button class="primary big" onclick={() => onstart(null)}><Play size={18} fill="currentColor" strokeWidth={0} /> Start <kbd>Enter</kbd></button>
      <button class="big" aria-pressed={list} onclick={() => (list = !list)}><List size={18} /> {list ? 'Hide the list' : 'See all as a list'}</button>
      {@render hints()}
    </div>
  {:else}
    <h1>Nothing needs you</h1>
    <p class="lead">When Cratewise finds a genre or a missing detail but isn’t sure, it asks here. “Suggest genres” compares songs without a real genre with the rest of your library.</p>
    <div class="go"><a class="button big primary" href={href('library')}>Back to the library</a>{@render hints()}</div>
  {/if}
  {#if review.last}
    <p class="last">Your last answer was for {songs(review.last.songs)}, {date(review.last.created_at)}. <button class="link" onclick={() => review.undo()}><Undo2 size={16} /> Undo it</button></p>
  {/if}

  {#if open.length && !list}
    <div class="kinds">
      {#each kinds as k (k.kind)}
        <button class="kind" onclick={() => onstart(k.kind)}>
          <span class="fan" aria-hidden="true">{#each k.covers as id, i (id)}<span style:left="{i * 17}%"><Artwork trackId={id} size="fill" seed={String(id)} radius="var(--radius)" /></span>{/each}</span>
          <strong>{k.name}</strong>
          <span>{k.text}</span>
          <span class="num"><b>{k.qs.length === 1 ? '1 question' : `${k.qs.length.toLocaleString()} questions`}</b>{k.n > k.qs.length ? ` for ${songs(k.n)}` : ''}</span>
        </button>
      {/each}
    </div>
  {:else if open.length}
    <ul class="list">
      {#each open.slice(0, shown) as q (q.key)}
        {@const s = review.song(q, q.ids[0])}
        <li>
          <button class="icon" disabled={!s} aria-label="Listen to {s ? songName(s) : 'the first song'}" onclick={() => s && listen(s)}><PlayIcon playing={playing(s)} size={16} /></button>
          <Artwork trackId={q.ids[0]} size={40} seed={s?.artist} radius="var(--radius-sm)" />
          <button class="open" onclick={() => onstart(null, q)}>
            <span class="clip">{asks(q, q.ids.length === 1)}</span>
            <span class="clip muted">{q.ids.length > 1 && q.kind !== 'recording' ? `${title(q)}, ${songs(q.ids.length)}` : s ? `${songName(s)}, ${s.artist ?? 'unknown artist'}` : ''}</span>
          </button>
          {#if q.kind !== 'recording' && q.how !== 'check' && !q.other}
            <button aria-label="Yes: {asks(q, false)}" onclick={() => onyes(q, true)}><Check size={16} /> Yes</button>
            <button class="ghost" aria-label="No: {asks(q, false)}" onclick={() => onyes(q, false)}><X size={16} /> No</button>
          {/if}
        </li>
      {/each}
    </ul>
    {#if open.length > shown}<button onclick={() => (shown += STEP)}>Show more ({(open.length - shown).toLocaleString()} left)</button>{/if}
  {/if}
  {#if changed}
    <section class="changed">
      <div>
        <h2>Did your view change?</h2>
        <p>Songs that sound alike, but you answered differently, weeks apart. Which answer holds?</p>
      </div>
      <a class="button" href={href('views')}>{changed} {changed === 1 ? 'pair' : 'pairs'} to look at</a>
    </section>
  {/if}
  <Drafts />
</div>

<style>
  .start {
    max-width: 1184px;
    min-height: 100%;
    margin: 0 auto;
    padding: min(9vh, calc(var(--s-9) * 1.8)) var(--s-8) var(--s-9);
  }
  h1 {
    margin: 0;
    font-size: var(--t-7);
  }
  .lead {
    max-width: 40em;
    margin: var(--s-5) 0 0;
    font-size: var(--t-4);
    color: var(--muted);
  }
  .go {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin: var(--s-8) 0 var(--s-6);
  }
  .last {
    margin: 0;
    color: var(--muted);
  }
  .changed {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
    margin-top: var(--s-8);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .changed h2 { margin: 0; font-size: var(--t-4); }
  .changed p { margin: var(--s-2) 0 0; color: var(--muted); }
  .kinds {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s-8);
    margin-top: var(--s-8);
  }
  .kind,
  .kind:hover:not(:disabled) {
    display: grid;
    justify-content: stretch;
    align-content: start;
    gap: var(--s-2);
    padding: 0;
    background: none;
    color: var(--muted);
    text-align: left;
    white-space: normal;
    font-weight: 400;
  }
  .kind strong {
    font-size: var(--t-4);
    font-weight: 600;
    color: var(--text);
  }
  .kind b {
    font-weight: 600;
    color: var(--text);
  }
  .fan {
    position: relative;
    display: block;
    aspect-ratio: 2.6;
    margin-bottom: var(--s-4);
  }
  .fan > span {
    position: absolute;
    top: 0;
    width: 32%;
    border-radius: var(--radius);
    box-shadow: var(--shadow-sm);
    transition: transform var(--slow) var(--ease);
  }
  .kind:hover .fan > span:nth-child(n + 2),
  .kind:focus-visible .fan > span:nth-child(n + 2) {
    transform: translateX(8%);
  }
  .list {
    margin: var(--s-6) 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: calc(var(--row) + 8px);
    border-bottom: 1px solid var(--border);
  }
  .open {
    flex: 1;
    min-width: 0;
    min-height: var(--row);
    display: grid;
    justify-content: stretch;
    align-content: center;
    gap: 0;
    padding: 0 var(--s-4);
    background: none;
    text-align: left;
    font-size: var(--t-3);
  }
  .open .muted {
    font-size: var(--t-2);
    font-weight: 400;
  }
</style>
