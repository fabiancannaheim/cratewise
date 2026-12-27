<script lang="ts">
  // From one music folder to others, for example from a test copy to the real library: the
  // same files keep every answer and result (D-057). Music files are only read.
  import { X } from '@lucide/svelte'
  import { api, errorText, type Root } from '../lib/api'
  import { plural } from '../lib/format'
  import { whenJobDone } from '../lib/jobs.svelte'
  import { toast } from '../lib/toast.svelte'
  import Dialog from './Dialog.svelte'
  import FolderPicker from './FolderPicker.svelte'

  let { root, onclose, ondone }: { root: Root; onclose: () => void; ondone: () => void } = $props()

  let folders = $state<string[]>([])
  let next = $state('')
  let analyze = $state(true)
  let busy = $state(false)
  let error = $state<string | null>(null)

  const all = $derived([...new Set([...folders, next.trim()])].filter(Boolean))

  function another() {
    folders = all
    next = ''
  }

  async function start() {
    busy = true
    error = null
    try {
      const { job_id } = await api.post<{ job_id: number }>(`/api/roots/${root.id}/switch`, { paths: all, analyze })
      toast('Switching: progress is shown on the left.')
      whenJobDone(job_id, (job) => {
        const r = (job.result ?? {}) as Record<string, number>
        if (job.status === 'completed')
          toast(
            `Switched. ${plural(r.moved, 'track')} kept what Cratewise knew, ${r.new.toLocaleString()} new` +
              (r.left_behind ? `, ${r.left_behind.toLocaleString()} only in the old folder.` : '.'),
          )
        else toast(`Not switched, nothing was changed. ${job.status === 'failed' ? (job.message ?? '') : ''}`, { tone: 'error' })
        ondone()
      })
      onclose()
    } catch (e) {
      error = errorText(e)
    } finally {
      busy = false
    }
  }
</script>

<Dialog title="Switch to another folder" width="36rem" {onclose}>
  <p>Instead of <strong>{root.path}</strong>, Cratewise will use the folders you choose here.</p>
  <ul>
    <li>Files that are exactly the same keep your answers, edits and the analysis.</li>
    <li>What is only in the old folder disappears from your lists. Switch back to see it again.</li>
    <li>Your music files are only read. Nothing is moved or changed.</li>
  </ul>
  {#each folders as folder (folder)}
    <div class="picked">
      <span class="clip" title={folder}>{folder}</span>
      <button class="icon" aria-label="Remove {folder}" title="Remove" onclick={() => (folders = folders.filter((f) => f !== folder))}><X size={14} /></button>
    </div>
  {/each}
  <FolderPicker bind:value={next} />
  <button class="ghost another" disabled={!next.trim()} onclick={another}>Add another folder</button>
  <label class="check"><input type="checkbox" bind:checked={analyze} /> Analyze the new tracks right after (1–2 seconds per track)</label>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#snippet buttons()}
    <button onclick={onclose}>Cancel</button>
    <button class="primary" disabled={!all.length || busy} onclick={start}>{all.length > 1 ? `Switch to ${all.length} folders` : 'Switch'}</button>
  {/snippet}
</Dialog>

<style>
  ul {
    margin: 0 0 var(--s-6);
    padding-left: var(--s-6);
    color: var(--muted);
  }
  strong {
    overflow-wrap: anywhere;
  }
  .picked {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4);
    margin-bottom: var(--s-3);
  }
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .another {
    margin: var(--s-3) 0 var(--s-5);
  }
  .check {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
</style>
