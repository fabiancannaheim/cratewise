<script lang="ts">
  // Settings → Discogs (M14): one pass over Discogs' free monthly data. Starts only here.
  import { Check, Download, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { bytes } from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  type Status = { dump: string | null; found: number; tracks: number }
  let st = $state<Status | null>(null)
  let starting = $state(false)
  let box: HTMLDivElement
  const job = $derived(jobState.jobs.find((j) => j.kind === 'discogs' && ['queued', 'running', 'paused'].includes(j.status)))
  const month = (dump: string) =>
    new Date(Number(dump.slice(0, 4)), Number(dump.slice(4, 6)) - 1).toLocaleDateString('en', { month: 'long', year: 'numeric' })

  async function load() {
    try {
      st = await api.get<Status>('/api/discogs')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => {
    load().then(() => route.params.get('to') === 'discogs' && box.closest('section')?.scrollIntoView())
    return whenJobFinishes(load)
  })

  async function start() {
    starting = true
    try {
      await api.post('/api/jobs', { kind: 'discogs', params: {} })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      starting = false
    }
  }
  async function forget() {
    if (!(await ask({ title: 'Remove what Discogs found?', text: 'Labels, catalogue numbers, years and genres from Discogs disappear again. Your own values and the ones you accepted stay.', action: 'Remove' }))) return
    try {
      st = await api.del<Status>('/api/discogs')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div bind:this={box}>
<p class="muted">
  Fills in missing labels, catalogue numbers, years and genres. Discogs gives its whole database away every month
  (<a href="https://data.discogs.com/" target="_blank" rel="noreferrer">data.discogs.com</a>). Cratewise reads it once while
  it downloads and keeps only what fits your tracks. No account needed, and nothing about your music is sent.
</p>
{#if job}
  <div class="row" aria-live="polite">
    <progress max={job.total || 1} value={job.done ?? 0} aria-label="Reading Discogs"></progress>
    <span class="muted num">{bytes(job.done ?? 0)}{job.total ? ` of ${bytes(job.total)}` : ''}</span>
  </div>
{:else if st}
  {#if st.dump}
    <p><span class="tone-ok"><Check size={14} /></span> {st.found.toLocaleString()} of {st.tracks.toLocaleString()} tracks found in the data of {month(st.dump)}.</p>
  {/if}
  <div class="row">
    <button class={st.dump ? '' : 'primary'} disabled={starting || !st.tracks} onclick={start}><Download size={15} /> {st.dump ? 'Look again' : 'Look up my tracks'}</button>
    {#if st.dump}<button onclick={forget}><Trash2 size={14} /> Remove what was found</button>{/if}
  </div>
  <p class="muted small">Downloads about 11 GB and takes half an hour or more, depending on your connection. None of it stays on your disk.</p>
  <p class="muted small">Data provided by Discogs (CC0). Cratewise isn’t affiliated with, sponsored or endorsed by Discogs.</p>
{/if}
</div>

<style>
  p {
    margin: 0 0 var(--s-5);
    max-width: 68ch;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-5);
  }
  progress {
    width: 260px;
    accent-color: var(--accent);
  }
</style>
