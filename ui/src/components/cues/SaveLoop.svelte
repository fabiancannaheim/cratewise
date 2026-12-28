<script lang="ts">
  // A loop as a new WAV for the studio (S6). The folder is remembered.
  import { onMount } from 'svelte'
  import { api, errorText } from '../../lib/api'
  import type { Cue } from '../../lib/cues.svelte'
  import { toast } from '../../lib/toast.svelte'
  import Dialog from '../Dialog.svelte'
  import FolderPicker from '../FolderPicker.svelte'

  let { trackId, loop, onclose }: { trackId: number; loop: Cue; onclose: () => void } = $props()

  let folder = $state('')
  let error = $state<string | null>(null)
  let busy = $state(false)
  onMount(async () => {
    const kept = (await api.get<Record<string, unknown>>('/api/ui-settings').catch(() => ({}) as Record<string, unknown>)).loop_folder
    if (typeof kept === 'string' && !folder) folder = kept
  })

  async function save() {
    busy = true
    error = null
    try {
      const { name } = await api.post<{ name: string }>(`/api/tracks/${trackId}/loop`, { time_ms: loop.time_ms, end_ms: loop.end_ms, beats: loop.beats, folder: folder.trim() })
      api.put('/api/ui-settings/loop_folder', folder.trim()).catch(() => {}) // only saves typing next time
      toast(`Saved: ${name}`)
      onclose()
    } catch (e) {
      error = errorText(e)
    }
    busy = false
  }
</script>

<Dialog title="Save the loop as WAV" width="34rem" {onclose}>
  <p>A new file with tempo and key in its name, cut exactly to the loop. The song stays as it is.</p>
  <FolderPicker bind:value={folder} />
  {#if error}<p class="tone-bad" role="alert">{error}</p>{/if}
  <p class="muted small">Using a loop from someone else's song in a release needs their permission. Cratewise can't check that for you.</p>
  {#snippet buttons()}
    <button onclick={onclose}>Cancel</button>
    <button class="primary" disabled={busy || !folder.trim()} onclick={save}>{busy ? 'Saving…' : 'Save'}</button>
  {/snippet}
</Dialog>

<style>
  p {
    margin: 0 0 var(--s-5);
  }
  p:last-of-type {
    margin: var(--s-5) 0 0;
  }
</style>
