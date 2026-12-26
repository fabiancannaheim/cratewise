<script lang="ts">
  // Set (or rule out) one genre on many tracks at once. Saved in Cratewise only; your
  // choice wins over tags and later sources, and survives rescans.
  import { api } from '../lib/api'
  import { genreChange, genreState, pathOf, type GenreNode } from '../lib/genres.svelte'
  import Dialog from './Dialog.svelte'
  import GenrePicker from './GenrePicker.svelte'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let genre = $state<GenreNode | null>(null)
  let mode = $state<'accepted' | 'rejected' | 'reset'>('accepted')
  let saving = $state(false)

  const n = $derived(ids.length)
  const what = $derived(`${n.toLocaleString()} track${n === 1 ? '' : 's'}`)

  async function save(e: SubmitEvent) {
    e.preventDefault()
    if (!genre) return
    saving = true
    const g = genre
    const msg = mode === 'accepted' ? `${g.name} added to ${what}.` : mode === 'rejected' ? `Not ${g.name}: ${what}.` : `${g.name} back to automatic for ${what}.`
    const r = await genreChange(
      () => api.put('/api/tracks/genres', { track_ids: ids, genre_id: g.id, verdict: mode === 'reset' ? null : mode }),
      msg,
    )
    saving = false
    if (r !== undefined) onclose()
  }

</script>

<Dialog title="Genre for {what}" width="28rem" {onclose}>
  <form id="genre-many" onsubmit={save}>
      {#if genre}
        <div class="chosen">
          <strong>{genre.name}</strong>
          <span class="muted small">{pathOf(genre.id, genreState.byId).slice(0, -1).map((x) => x.name).join(' › ') || 'top level'}</span>
          <button type="button" class="small link" onclick={() => (genre = null)}>Change</button>
        </div>
      {:else}
        <GenrePicker label="Genre" autofocus onpick={(g) => (genre = g)} />
      {/if}
      <fieldset>
        <legend class="sr-only">What to do</legend>
        <label class="opt"><input type="radio" bind:group={mode} value="accepted" /> Add this genre</label>
        <label class="opt"><input type="radio" bind:group={mode} value="rejected" /> Not this genre (hide it, even if a tag says so)</label>
        <label class="opt"><input type="radio" bind:group={mode} value="reset" /> Forget what I set (back to automatic)</label>
      </fieldset>
      <p class="faint small">A more specific genre replaces a broader one: adding Slow House to House tracks shows Slow House.</p>
  </form>
  {#snippet buttons()}
    <button type="button" onclick={onclose}>Cancel</button>
    <button form="genre-many" type="submit" class="primary" disabled={saving || !genre}>{saving ? 'Saving…' : 'Save'}</button>
  {/snippet}
</Dialog>

<style>
  form {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
  }
  .chosen {
    display: flex;
    gap: var(--s-3);
    align-items: baseline;
  }
  fieldset {
    border: 0;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .opt {
    display: flex;
    gap: var(--s-3);
    align-items: center;
  }
  p {
    margin: 0;
  }
</style>
