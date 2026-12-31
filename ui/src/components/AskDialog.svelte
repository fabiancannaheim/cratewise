<script lang="ts">
  import { asking, reply } from '../lib/ask.svelte'
  import Dialog from './Dialog.svelte'

  let text = $state('')
  let ticked = $state(false)
  $effect(() => {
    text = asking.q?.input?.value ?? ''
    ticked = asking.q?.option?.on ?? false
  })
  const q = $derived(asking.q)
  function submit(e: SubmitEvent) {
    e.preventDefault()
    if (!q?.input) reply(q?.option && ticked ? 'option' : 'yes')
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
      {#if q.option}<label class="tick"><input type="checkbox" bind:checked={ticked} /> {q.option.label}</label>{/if}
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
  .tick {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin-top: var(--s-5);
  }
  span {
    color: var(--muted);
  }
</style>
