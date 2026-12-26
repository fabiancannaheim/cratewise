<script lang="ts">
  import { asking, reply } from '../lib/ask.svelte'
  import Dialog from './Dialog.svelte'

  let text = $state('')
  $effect(() => {
    text = asking.q?.input?.value ?? ''
  })
  const q = $derived(asking.q)
  function submit(e: SubmitEvent) {
    e.preventDefault()
    if (!q?.input) reply('yes')
    else if (text.trim()) reply(text.trim())
  }
</script>

{#if q}
  <Dialog title={q.title} onclose={() => reply(null)}>
    <form id="ask" onsubmit={submit}>
      {#if q.text}<p class="muted">{q.text}</p>{/if}
      {#if q.input}
        <label>
          <span>{q.input.label}</span>
          <input bind:value={text} placeholder={q.input.placeholder} />
        </label>
      {/if}
    </form>
    {#snippet buttons()}
      <button onclick={() => reply(null)}>Cancel</button>
      <button form="ask" type="submit" class={q.danger ? 'danger' : 'primary'} disabled={!!q.input && !text.trim()}>{q.action}</button>
    {/snippet}
  </Dialog>
{/if}

<style>
  p {
    margin: 0;
  }
  label {
    display: grid;
    gap: var(--s-2);
  }
  span {
    color: var(--muted);
  }
</style>
