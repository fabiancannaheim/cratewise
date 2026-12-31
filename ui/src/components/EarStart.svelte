<script lang="ts">
  // What the user's ear can teach (D-111): everything the sound models only guess, and questions
  // with a name of their own. One line each: how many answers, and whether it is in use.
  import { ArrowRight, Plus, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { loadDims } from '../lib/space/dims.svelte'
  import { toast } from '../lib/toast.svelte'
  import Loading from './Loading.svelte'

  type Scale = { key: string; name: string; low: string; high: string; own: boolean; answers: number; used: boolean }
  let { first, steady }: { /** Answers until the first result, and until it is steady. */ first: number; steady: number } = $props()

  let scales = $state.raw<Scale[] | null>(null)
  let error = $state<string | null>(null)
  let name = $state('')
  let low = $state('')
  let high = $state('')
  let busy = $state(false)

  async function load() {
    error = null
    try {
      scales = await api.get<Scale[]>('/api/ear')
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)
  const own = $derived(scales?.filter((s) => s.own) ?? [])
  // What was begun stands first.
  const guessed = $derived((scales?.filter((s) => !s.own) ?? []).sort((a, b) => b.answers - a.answers))

  async function add(e: SubmitEvent) {
    e.preventDefault()
    if (!name.trim()) return
    busy = true
    try {
      const { key } = await api.post<{ key: string }>('/api/ear', { name, low, high })
      navigate('ear', { for: key })
    } catch (err) {
      toast(errorText(err), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  async function remove(s: Scale) {
    const text = s.answers ? `Your ${s.answers} ${s.answers === 1 ? 'answer' : 'answers'} and what was learned from them go too. This can’t be undone.` : 'There are no answers yet.'
    if (!(await ask({ title: `Delete “${s.name}”?`, text, action: 'Delete', danger: s.answers > 0 }))) return
    try {
      await api.del(`/api/ear/${s.key}`)
      void loadDims(true)
      await load()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  const state_ = (s: Scale) =>
    s.used ? 'in use' : s.answers >= first ? 'result ready' : s.answers ? `${first - s.answers} more until the first result` : 'not started'
</script>

{#snippet line(s: Scale)}
  <li>
    <a href={href('ear', { for: s.key })}>
      <b class="clip">{s.name}</b>
      <span class="ends clip">{s.low} <span aria-hidden="true">↔</span><span class="sr-only">to</span> {s.high}</span>
      <span class="bar" aria-hidden="true"><i style:width="{Math.min(100, (100 * s.answers) / steady)}%"></i></span>
      <span class={['how num', { on: s.used }]}>{#if s.answers}<b>{s.answers}</b>{' · '}{/if}{state_(s)}</span>
      <ArrowRight size={16} />
    </a>
    {#if s.own}<button class="ghost icon" aria-label="Delete {s.name}" title="Delete" onclick={() => remove(s)}><Trash2 size={16} /></button>{/if}
  </li>
{/snippet}

<div class="start">
  <h1>What should Cratewise learn from you?</h1>
  <p class="lead">You hear two songs and say which one has more of it. After {first} answers you see how well Cratewise understands you, and from about {steady} it’s steady. Pick the few that matter when you play.</p>
  {#if error}
    <Loading {error} onretry={load} />
  {:else if !scales}
    <Loading rows={8} height="48px" />
  {:else}
    <section aria-labelledby="ear-own">
      <h2 id="ear-own">Your own</h2>
      {#if own.length}<ul>{#each own as s (s.key)}{@render line(s)}{/each}</ul>{/if}
      <form onsubmit={add}>
        <label>Name <input bind:value={name} maxlength="40" placeholder="Sunrise" /></label>
        <label>Least of it <input bind:value={low} maxlength="24" placeholder="not at all" /></label>
        <label>Most of it <input bind:value={high} maxlength="24" placeholder={name.trim().slice(0, 24) || 'perfect for sunrise'} /></label>
        <button class={{ primary: name.trim() }} disabled={busy || !name.trim()}><Plus size={16} /> Start</button>
      </form>
      <p class="muted">Anything you can hear: the last song of the night, a warehouse, a beach. What isn’t in the sound can’t be learned, and the result will say so.</p>
    </section>
    <section aria-labelledby="ear-guessed">
      <h2 id="ear-guessed">Guessed by Cratewise today</h2>
      <ul>{#each guessed as s (s.key)}{@render line(s)}{/each}</ul>
    </section>
  {/if}
</div>

<style>
  .start {
    display: grid;
    gap: var(--s-7);
    width: 100%;
    max-width: 960px;
    margin: 0 auto;
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
  }
  .lead {
    max-width: 68ch;
    margin: calc(-1 * var(--s-5)) 0 0;
    color: var(--muted);
  }
  h2 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-4);
  }
  ul {
    margin: 0 0 var(--s-5);
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    border-bottom: 1px solid var(--border);
  }
  li a {
    flex: 1;
    min-width: 0;
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 4fr) 120px 220px 16px;
    align-items: center;
    gap: var(--s-6);
    min-height: var(--row);
    padding: 0 var(--s-4);
    border-radius: var(--radius);
    color: var(--text);
    text-decoration: none;
  }
  li a:hover {
    background: var(--surface);
  }
  .ends,
  .how {
    color: var(--muted);
    font-size: var(--t-2);
  }
  .how b,
  .on {
    color: var(--text);
  }
  .bar {
    height: 4px;
    border-radius: var(--r-full);
    background: var(--surface-3);
  }
  .bar i {
    display: block;
    height: 100%;
    border-radius: var(--r-full);
    background: var(--text);
  }
  form {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--s-4);
  }
  label {
    flex: 1;
    display: grid;
    gap: var(--s-2);
    font-size: var(--t-2);
    color: var(--muted);
  }
  section > .muted {
    margin: var(--s-4) 0 0;
    font-size: var(--t-2);
  }
</style>
