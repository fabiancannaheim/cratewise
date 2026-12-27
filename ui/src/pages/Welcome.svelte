<script lang="ts">
  import { Clock, FolderPlus, ShieldCheck } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { navigate } from '../lib/router.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'

  let { onadded }: { onadded: () => void } = $props()

  let path = $state('')
  let busy = $state(false)
  let error = $state<string | null>(null)

  async function start() {
    busy = true
    error = null
    try {
      await api.post('/api/roots', { path: path.trim() })
      // Jobs run one after another: the analysis starts when the scan is done.
      await api.post('/api/jobs', { kind: 'scan' })
      await api.post('/api/jobs', { kind: 'analyze' })
      navigate('library')
      onadded()
    } catch (e) {
      error = errorText(e)
    } finally {
      busy = false
    }
  }

  // A waveform as the first picture.
  const bars = Array.from({ length: 60 }, (_, i) => 6 + 60 * Math.abs(Math.sin(i * 0.9) * Math.sin(i / 19.1)))
</script>

<div class="page">
  <div class="welcome">
    <svg class="mark" viewBox="0 0 360 72" aria-hidden="true">
      {#each bars as h, i (i)}<rect x={i * 6} y={36 - h / 2} width="3.5" height={h} rx="1.75" style:fill={i % 7 === 3 ? 'var(--wave-mid)' : 'var(--wave-low)'} />{/each}
    </svg>
    <h1>Welcome to Cratewise</h1>
    <p class="lead">Pick the folder with your music. Cratewise listens to every song and shows you what you own.</p>
    <label for="folder">Music folder</label>
    <FolderPicker bind:value={path} />
    {#if error}<p class="error">{error}</p>{/if}
    <button class="primary big" disabled={!path.trim() || busy} onclick={start}>{busy ? 'Starting…' : 'Start scan'}</button>
    <ul>
      <li><ShieldCheck size={16} /> Nothing in the folder is changed, moved or deleted.</li>
      <li><Clock size={16} /> Listening takes 1–2 seconds per song. You can browse meanwhile.</li>
      <li><FolderPlus size={16} /> More folders can be added later in Settings.</li>
    </ul>
  </div>
</div>

<style>
  .welcome {
    max-width: 640px;
    margin: var(--s-9) auto;
  }
  .mark {
    width: 100%;
    margin-bottom: var(--s-7);
  }
  h1 {
    margin: 0 0 var(--s-3);
    font-size: var(--t-7);
    line-height: 1.1;
    letter-spacing: -0.02em;
  }
  .lead {
    margin: 0 0 var(--s-7);
    font-size: var(--t-4);
    color: var(--muted);
  }
  label {
    display: block;
    margin-bottom: var(--s-3);
    font-weight: 600;
  }
  .big {
    margin: var(--s-6) 0 var(--s-7);
    padding: 0 var(--s-7);
    min-height: var(--control-l);
    font-size: var(--t-4);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--s-3);
    color: var(--muted);
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
</style>
