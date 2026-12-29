<script lang="ts">
  // Every change to the genre tree and to what names mean, newest first (D-116). Any of them
  // can be undone unless a later one builds on it; or the whole tree goes back to a moment.
  import { Redo2, Undo2 } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { day, plural, time } from '../lib/format'
  import { genreChange, genreState, undoGenreStep, type GenreStep } from '../lib/genres.svelte'
  import EmptyState from './EmptyState.svelte'
  import Loading from './Loading.svelte'

  let steps = $state<GenreStep[] | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    try {
      steps = await api.get<GenreStep[]>('/api/genres/history')
      error = null
    } catch (e) {
      error = errorText(e)
    }
  }
  $effect(() => {
    void genreState.version
    void load()
  })

  async function run(what: () => Promise<unknown>) {
    busy = true
    await what()
    busy = false
  }
  const goBack = (s: GenreStep) =>
    genreChange(() => api.post<{ step: number }>(`/api/genres/history/${s.id}/return`, {}), 'Your genres are as they were then.')

  const days = $derived.by(() => {
    const out: { day: string; steps: GenreStep[] }[] = []
    for (const s of steps ?? []) {
      const d = day(s.at)
      if (out.at(-1)?.day !== d) out.push({ day: d, steps: [] })
      out.at(-1)?.steps.push(s)
    }
    return out
  })
</script>

{#if steps === null}
  <Loading {error} onretry={load} />
{:else if !steps.length}
  <EmptyState icon={Undo2} title="No changes yet" text="Whatever you change about your genres is listed here, and you can take it back at any time." />
{:else}
  <p class="muted intro">Try things out: everything here can be undone, and an undo too.</p>
  {#each days as d (d.day)}
    <h2>{d.day}</h2>
    <ul>
      {#each d.steps as s (s.id)}
        <li class={{ gone: s.undone }}>
          <span class="muted when">{time(s.at)}</span>
          <span class="what">
            {s.what}
            {#if s.songs}<span class="muted small-text">your answers about {plural(s.songs, 'song')}</span>{/if}
          </span>
          <span class="acts">
            {#if s.id !== steps[0].id}
              <button disabled={busy} onclick={() => run(() => goBack(s))} title="Your genres as they were right after this change">Back to here</button>
            {/if}
            {#if s.undone}
              <span class="muted">Undone</span>
            {:else}
              <button disabled={busy} onclick={() => run(() => undoGenreStep(s.id))} aria-label={`${s.is_undo ? 'Bring back' : 'Undo'}: ${s.what}`}>
                {#if s.is_undo}<Redo2 size={16} /> Bring back{:else}<Undo2 size={16} /> Undo{/if}
              </button>
            {/if}
          </span>
        </li>
      {/each}
    </ul>
  {/each}
{/if}

<style>
  .intro {
    margin: var(--s-5) 0;
  }
  h2 {
    margin: var(--s-6) 0 var(--s-3);
    font-size: var(--t-3);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  li {
    display: grid;
    grid-template-columns: 4rem minmax(0, 1fr) auto;
    gap: var(--s-5);
    align-items: center;
    min-height: var(--row);
    padding: var(--s-3) var(--s-4);
    border-bottom: 1px solid var(--border);
  }
  .what {
    display: grid;
    overflow-wrap: anywhere;
  }
  .gone .what {
    color: var(--muted);
  }
  .when,
  .small-text {
    font-size: var(--t-2);
  }
  .acts {
    display: flex;
    gap: var(--s-4);
    align-items: center;
    justify-content: flex-end;
  }
</style>
