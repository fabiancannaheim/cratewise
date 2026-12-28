<script lang="ts">
  // How a song is built (S1): how long it takes to come in and go out, and how many breaks. Songs
  // from before this existed are only read again when asked.
  import { onMount } from 'svelte'
  import { AudioLines } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { toast } from '../lib/toast.svelte'

  let { params, update }: { params: URLSearchParams; update: (changes: Record<string, string | null>) => void } = $props()

  const ROWS = [
    { param: 'intro_min', name: 'Intro' },
    { param: 'bass_in_min', name: 'Before the bass comes in' },
    { param: 'outro_min', name: 'Outro' },
  ]
  const BARS = ['8', '16', '32']
  const BREAKS = [
    { name: 'None', from: '0', to: '0' },
    { name: '1', from: '1', to: '1' },
    { name: '2', from: '2', to: '2' },
    { name: '3 or more', from: '3', to: null },
  ]
  const any = $derived(!params.has('breaks_min') && !params.has('breaks_max'))

  let read = $state<{ songs: number; done: number } | null>(null)
  let asked = $state(false)
  onMount(async () => {
    read = await api.get<{ songs: number; done: number }>('/api/tracks/parts').catch(() => null)
  })
  const missing = $derived(read ? read.songs - read.done : 0)

  async function start() {
    asked = true
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { parts: true } })
      toast('Cratewise reads the songs in the background. You can go on working.', { tone: 'info' })
    } catch (e) {
      asked = false
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div class="body">
  {#each ROWS as r (r.param)}
    <h2>{r.name}</h2>
    <div class="seg" role="group" aria-label={r.name}>
      <button aria-pressed={!params.has(r.param)} onclick={() => update({ [r.param]: null })}>Any</button>
      {#each BARS as n (n)}<button aria-pressed={params.get(r.param) === n} onclick={() => update({ [r.param]: n })}>{n}+ bars</button>{/each}
    </div>
  {/each}
  <h2>Breaks</h2>
  <div class="seg" role="group" aria-label="Breaks">
    <button aria-pressed={any} onclick={() => update({ breaks_min: null, breaks_max: null })}>Any</button>
    {#each BREAKS as b (b.name)}<button aria-pressed={params.get('breaks_min') === b.from && params.get('breaks_max') === b.to} onclick={() => update({ breaks_min: b.from, breaks_max: b.to })}>{b.name}</button>{/each}
  </div>
  {#if missing > 0}
    <p class="muted">{read!.done ? `${missing.toLocaleString()} of ${read!.songs.toLocaleString()} songs aren't read for this yet, or were read before it got better.` : 'Your songs have to be read once more for this.'} It runs in the background and can take as long as the first analysis.</p>
    <button disabled={asked} onclick={start}><AudioLines size={16} /> {asked ? 'Asked for' : 'Find the parts'}</button>
  {:else}<p class="muted">Found by listening for changes, so take it as a hint. Songs without a clear beat have no parts.</p>{/if}
</div>

<style>
  .body {
    display: grid;
    justify-items: start;
    gap: var(--s-3);
    max-width: 24rem;
    padding: var(--s-5);
  }
  h2 {
    margin: var(--s-3) 0 0;
    font-size: var(--t-3);
  }
  h2:first-child {
    margin-top: 0;
  }
  p {
    margin: var(--s-3) 0 0;
  }
</style>
