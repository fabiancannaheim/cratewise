<script lang="ts">
  // Settings → Sound models (M13): what they do, whose they are and under which licence;
  // downloaded only after the user accepts it, then used by the next analysis.
  import { AudioLines, Check, Download, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { bytes } from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { href, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  type Status = {
    installed: boolean
    size_bytes: number
    licence: { name: string; url: string; owner: string; home: string; terms: string }
    tracks_heard: number
    tracks: number
  }
  let st = $state<Status | null>(null)
  let accepted = $state(false)
  let starting = $state(false)
  let box: HTMLDivElement

  const active = (kind: string) => jobState.jobs.find((j) => j.kind === kind && ['queued', 'running', 'paused'].includes(j.status))
  const download = $derived(active('sound_models'))
  const analysis = $derived(active('analyze'))
  const left = $derived(st ? st.tracks - st.tracks_heard : 0)

  async function load() {
    try {
      st = await api.get<Status>('/api/sound-models')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => {
    load().then(() => route.params.get('to') === 'sound' && box.closest('section')?.scrollIntoView())
    return whenJobFinishes(load)
  })

  async function start(kind: string, params: Record<string, unknown>) {
    starting = true
    try {
      await api.post('/api/jobs', { kind, params })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      starting = false
    }
  }
  async function remove() {
    if (!(await ask({ title: 'Delete the sound models?', text: 'What they already heard stays in your library. You can download them again at any time.', action: 'Delete' }))) return
    try {
      st = await api.del<Status>('/api/sound-models')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div bind:this={box}>
  <p class="muted">
    Cratewise can listen to your music and tell how it sounds: calm or intense, dark or bright, with or without voice, and
    which songs sound alike. Everything happens on this computer. Nothing about your music is sent.
  </p>
  {#if st && !st.installed}
    <p class="muted">
      The models come from the {st.licence.owner}. They are free for non-commercial use only
      (<a href={st.licence.url} target="_blank" rel="noreferrer">{st.licence.name}</a>,
      <a href={st.licence.terms} target="_blank" rel="noreferrer">their terms</a>), so they aren't part of Cratewise.
    </p>
    {#if download}
      <div class="row" aria-live="polite">
        <progress max={download.total ?? st.size_bytes} value={download.done ?? 0} aria-label="Download"></progress>
        <span class="muted num">{bytes(download.done ?? 0)} of {bytes(st.size_bytes)}</span>
      </div>
    {:else}
      <label class="agree"><input type="checkbox" bind:checked={accepted} /> I accept the licence and use them non-commercially</label>
      <button class="primary" disabled={!accepted || starting} onclick={() => start('sound_models', { accept_licence: true })}><Download size={15} /> Download ({bytes(st.size_bytes)})</button>
    {/if}
  {:else if st}
    <p><span class="tone-ok"><Check size={14} /></span> Ready. {st.tracks_heard.toLocaleString()} of {st.tracks.toLocaleString()} tracks heard.</p>
    <div class="row">
      {#if analysis}<a class="button" href={href('jobs')}>Listening now, see Jobs</a>
      {:else if left}<button class="primary" disabled={starting} onclick={() => start('analyze', {})}><AudioLines size={15} /> Listen to {left.toLocaleString()} {left === 1 ? 'track' : 'tracks'}</button>{/if}
      <button onclick={remove} disabled={!!analysis}><Trash2 size={14} /> Delete the models</button>
    </div>
    <p class="muted small">Models: {st.licence.owner}, <a href={st.licence.url} target="_blank" rel="noreferrer">{st.licence.name}</a>.</p>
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
  .agree {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin-bottom: var(--s-5);
  }
  progress {
    width: 260px;
    accent-color: var(--accent);
  }
</style>
