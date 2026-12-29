<script lang="ts">
  // Which folders the samples come from. They are only read.
  import { FolderPlus, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { plural } from '../lib/format'
  import { loadSamples, places, readSamples } from '../lib/samples.svelte'
  import { ask } from '../lib/ask.svelte'
  import FolderPicker from './FolderPicker.svelte'

  let { onread }: { onread?: () => void } = $props()
  let path = $state('')
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function attempt(fn: () => Promise<unknown>) {
    busy = true
    error = null
    try {
      await fn()
    } catch (e) {
      error = errorText(e)
    }
    busy = false
  }
  const add = (all: string[]) =>
    attempt(async () => {
      for (const p of all) await api.post('/api/samples/folders', { path: p })
      path = ''
      await loadSamples()
      await readSamples()
      onread?.()
    })
  const remove = (id: number, name: string) =>
    attempt(async () => {
      if (!(await ask({ title: 'Take this folder out?', text: `${name}: its samples leave this page, together with the kinds you corrected. The files stay where they are.`, action: 'Take out' }))) return
      await api.del(`/api/samples/folders/${id}`)
      await loadSamples()
    })
  const again = () =>
    attempt(async () => {
      await readSamples()
      onread?.()
    })
</script>

{#if places.folders.length}
  <ul>
    {#each places.folders as f (f.id)}
      <li>
        <span class="path" title={f.path}>{f.path}<small class="muted">{plural(f.samples - f.failed, 'sample')}{f.failed ? `, ${f.failed} can't be read` : ''}</small></span>
        <button class="icon" aria-label="Take out {f.path}" title="Take out" disabled={busy} onclick={() => remove(f.id, f.path)}><X size={18} /></button>
      </li>
    {/each}
  </ul>
{/if}
{#if places.suggested.length}
  <h3>Found on this computer</h3>
  <ul>
    {#each places.suggested as p (p)}
      <li>
        <span class="path" title={p}>{p}</span>
        <button disabled={busy} onclick={() => add([p])}><FolderPlus size={16} /> Add</button>
      </li>
    {/each}
  </ul>
{/if}
<h3>Another folder</h3>
<FolderPicker bind:value={path} />
{#if error}<p class="tone-bad" role="alert">{error}</p>{/if}
<div class="do">
  {#if places.folders.length}<button disabled={busy} onclick={again}>Look for new samples</button>{/if}
  <button class="primary" disabled={busy || !path.trim()} onclick={() => add([path.trim()])}>Add folder</button>
</div>

<style>
  ul {
    list-style: none;
    margin: 0 0 var(--s-6);
    padding: 0;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    min-height: var(--row);
    border-bottom: 1px solid var(--border);
  }
  .path {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  small {
    display: block;
    font-size: var(--t-2);
  }
  h3 {
    margin: 0 0 var(--s-4);
  }
  .do {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-4);
    margin-top: var(--s-6);
  }
</style>
