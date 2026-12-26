<script lang="ts">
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
</script>

<div class="page">
  <div class="welcome card">
    <h1>Welcome to Cratewise</h1>
    <p>
      Pick the folder with your music. Cratewise reads the files to find BPM, key, quality and duplicates.
      <strong>Nothing in the folder is changed, moved or deleted</strong> while it does that.
    </p>
    <label for="folder" class="muted">Music folder</label>
    <FolderPicker bind:value={path} />
    {#if error}<p class="error">{error}</p>{/if}
    <div class="actions">
      <button class="primary" disabled={!path.trim() || busy} onclick={start}>
        {busy ? 'Starting…' : 'Start scan'}
      </button>
    </div>
    <p class="muted small">
      A first scan reads every file's tags quickly; the audio analysis (BPM, key, quality) then takes about 1–2
      seconds per track and runs in the background. You can browse while it works. More folders can be added later
      in Settings.
    </p>
  </div>
</div>

<style>
  .welcome {
    max-width: 640px;
    margin: var(--s-9) auto;
    padding: var(--s-7) var(--s-7);
  }
  label {
    display: block;
    margin: var(--s-5) 0 var(--s-2);
  }
  .actions {
    margin-top: var(--s-5);
  }
  .small {
    font-size: var(--t-2);
    margin-top: var(--s-6);
  }
</style>
