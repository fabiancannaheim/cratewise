<script lang="ts">
  // One of the user's own tags on many songs at once, or off them. Saved in Cratewise only.
  import { onMount } from 'svelte'
  import { errorText } from '../lib/api'
  import { loadLabels, ownTag, ownTags, tagMany, type Label } from '../lib/labels.svelte'
  import { toast } from '../lib/toast.svelte'
  import Dialog from './Dialog.svelte'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let word = $state('')
  let on = $state(true)
  let busy = $state(false)
  const what = $derived(`${ids.length.toLocaleString()} song${ids.length === 1 ? '' : 's'}`)
  const tags = $derived(ownTags().filter((l) => on || l.own))
  onMount(() => void loadLabels())

  async function use(tag: Label | undefined) {
    if (!tag) return
    busy = true
    const done = await tagMany(ids, tag, on)
    busy = false
    if (done) onclose()
  }
  async function submit(e: SubmitEvent) {
    e.preventDefault()
    if (!word.trim() || busy) return
    try {
      await use(await ownTag(word))
    } catch (err) {
      toast(errorText(err), { tone: 'error' })
    }
  }
</script>

<Dialog title="Your tags on {what}" width="28rem" {onclose}>
  <div class="body">
    <fieldset>
      <legend class="sr-only">What to do</legend>
      <label class="opt"><input type="radio" bind:group={on} value={true} data-autofocus={ownTags().length ? '' : undefined} /> Add a tag</label>
      <label class="opt"><input type="radio" bind:group={on} value={false} disabled={!ownTags().some((l) => l.own)} /> Take a tag off</label>
    </fieldset>
    {#if tags.length}
      <div class="tags" role="group" aria-label="Your tags">
        {#each tags as l (l.id)}<button disabled={busy} onclick={() => use(l)}>{l.name} <span class="num faint">{l.own.toLocaleString()}</span></button>{/each}
      </div>
    {/if}
    {#if on}
      <form onsubmit={submit}>
        <input bind:value={word} maxlength="40" placeholder="A new word, like “organic”" aria-label="A new tag" />
        <button class="primary" disabled={busy || !word.trim()}>Add</button>
      </form>
    {/if}
  </div>
  {#snippet buttons()}<button onclick={onclose}>Cancel</button>{/snippet}
</Dialog>

<style>
  .body {
    display: grid;
    gap: var(--s-6);
  }
  fieldset {
    display: flex;
    gap: var(--s-6);
    margin: 0;
    padding: 0;
    border: 0;
  }
  .tags {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  form {
    display: flex;
    gap: var(--s-3);
  }
  form input {
    flex: 1;
    min-width: 0;
  }
</style>
