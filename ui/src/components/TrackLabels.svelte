<script lang="ts">
  // The deck's Mood tab: every label of the lists, one click each. Filled = the user
  // said so, dashed = Cratewise's guess (click to confirm, × to say no).
  import { X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { labelColor, labelState, loadLabels, setLabel, type LabelList, type TrackLabelList } from '../lib/labels.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  let { trackId, copies = [] }: { trackId: number; copies?: number[] } = $props()
  let mine = $state<Map<number, boolean>>(new Map()) // label -> is it a guess

  async function load(id: number) {
    try {
      const d = await api.get<TrackLabelList[]>(`/api/tracks/${id}/labels`)
      if (id === trackId) mine = new Map(d.flatMap((s) => s.labels.map((l) => [l.id, l.guess])))
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  $effect(() => {
    void loadLabels()
    load(trackId)
  })
  async function say(id: number, verdict: 'accepted' | 'rejected') {
    await setLabel([...new Set([trackId, ...copies])], id, verdict)
    await load(trackId)
  }
  // A new word goes on this song at once; one that exists already is just set.
  let word = $state('')
  async function tag(e: SubmitEvent) {
    e.preventDefault()
    const name = word.trim().replace(/\s+/g, ' ')
    if (!name) return
    const known = () => labelState.lists.find((s) => s.key === 'own')?.labels.find((l) => l.name.toLowerCase() === name.toLowerCase())
    try {
      if (!known()) labelState.lists = await api.post<LabelList[]>('/api/labels', { list: 'own', name })
      const l = known()
      if (l) await say(l.id, 'accepted')
      word = ''
    } catch (err) {
      toast(errorText(err), { tone: 'error' })
    }
  }
  const guessed = $derived([...mine.values()].some(Boolean))
</script>

<div class="lists">
  {#each labelState.lists as s (s.key)}
    <div class={{ all: s.key === 'own' }}>
      <h3>{s.name}</h3>
      <div class="chips">
        {#each s.labels as l (l.id)}
          {@const state = mine.get(l.id)}
          <span class={['chip', { own: state === false, guess: state === true }]} style:--c={labelColor(l)}>
            <button aria-pressed={state === false} onclick={() => say(l.id, state === false ? 'rejected' : 'accepted')} title={state === undefined ? `Mark as ${l.name}` : state ? 'A guess. Click to confirm' : 'You said so. Click to remove'}>
              {l.name}{#if state}<span class="sr-only"> (guess)</span>{/if}
            </button>
            {#if state}<button class="no" aria-label="Not {l.name}" title="Not {l.name}" onclick={() => say(l.id, 'rejected')}><X size={12} /></button>{/if}
          </span>
        {/each}
        {#if s.key === 'own'}
          <form onsubmit={tag}>
            <input bind:value={word} maxlength="40" placeholder="Your own word" aria-label="Add a tag of your own" />
            {#if word.trim()}<button class="small">Add</button>{/if}
          </form>
        {/if}
      </div>
    </div>
  {/each}
</div>
<p class="faint small">
  {guessed ? 'Dashed: guessed from the sound, compared with the rest of your library. Click to confirm.' : 'Click what fits.'}
  <a href={href('settings', { to: 'labels' })}>Edit the lists</a>, or <a href={href('ear')}>teach Cratewise your ear</a>
</p>

<style>
  .lists {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s-7);
  }
  .all {
    grid-column: 1 / -1;
  }
  form {
    display: flex;
    gap: var(--s-2);
  }
  form input {
    width: 11rem;
  }
  h3 {
    margin: 0 0 var(--s-3);
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .chip {
    display: inline-flex;
    align-items: center;
    border-radius: var(--r-full);
    border: 1px solid transparent;
    background: var(--surface-3);
    overflow: hidden;
  }
  .chip button {
    min-height: 28px;
    padding: 0 var(--s-4);
    border: 0;
    border-radius: var(--r-full);
    background: none;
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--muted);
  }
  .chip button:hover:not(:disabled) {
    color: var(--text);
    background: var(--surface-4);
  }
  .own {
    border-color: var(--c);
    background: color-mix(in srgb, var(--c) 30%, var(--surface-2));
  }
  .guess {
    border: 1px dashed var(--c);
    background: none;
  }
  .own button,
  .guess button {
    color: var(--text);
  }
  .own button {
    font-weight: 600;
  }
  .chip .no {
    padding: 0 var(--s-3) 0 var(--s-1);
    color: var(--muted);
  }
  p {
    margin: var(--s-5) 0 0;
  }
</style>
