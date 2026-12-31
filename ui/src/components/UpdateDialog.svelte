<script lang="ts">
  // What is new, and one button. Shown from the rail and from Settings.
  import { updates, update } from '../lib/updates.svelte'
  import Dialog from './Dialog.svelte'

  const close = () => !updates.busy && (updates.open = false)
</script>

{#if updates.open && updates.info?.version}
  <Dialog title="Cratewise {updates.info.version}" width="34rem" onclose={close}>
    <p class="muted">You have {updates.info.current}. Your library, settings and playlists stay as they are.</p>
    <div class="notes">{updates.info.notes || 'No notes for this version.'}</div>
    {#if updates.error}<p class="error" role="alert">{updates.error}</p>{/if}
    {#snippet buttons()}
      <button onclick={close} disabled={updates.busy}>Later</button>
      <button class="primary" onclick={update} disabled={updates.busy}>{updates.busy ? 'Updating, Cratewise restarts…' : 'Update and restart'}</button>
    {/snippet}
  </Dialog>
{/if}

<style>
  .notes {
    max-height: 40vh;
    overflow: auto;
    white-space: pre-wrap;
    line-height: 1.6;
  }
</style>
