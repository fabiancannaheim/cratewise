<script lang="ts">
  // Settings → Moods and set roles (M17): the three lists, yours to change.
  import { ArrowDown, ArrowUp, Pencil, Plus, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { labelColor, labelState, loadLabels, type Label, type LabelList } from '../lib/labels.svelte'
  import { route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  let box: HTMLDivElement
  onMount(() => {
    loadLabels(true).then(() => route.params.get('to') === 'labels' && box.closest('section')?.scrollIntoView())
  })

  async function change(call: Promise<LabelList[]>) {
    try {
      labelState.lists = await call
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function add(s: LabelList) {
    const name = await ask({ title: `New label: ${s.name}`, action: 'Add', input: { label: 'Name' } })
    if (name) await change(api.post('/api/labels', { list: s.key, name }))
  }
  async function rename(l: Label) {
    const name = await ask({ title: 'Rename label', action: 'Rename', input: { label: 'Name', value: l.name } })
    if (name && name !== l.name) await change(api.patch(`/api/labels/${l.id}`, { name }))
  }
  async function remove(l: Label) {
    const text = l.own ? `You set it on ${l.own.toLocaleString()} ${l.own === 1 ? 'track' : 'tracks'}. That is lost, and can't be undone.` : 'No track loses anything you set yourself.'
    if (await ask({ title: `Delete “${l.name}”?`, text, action: 'Delete', danger: true })) await change(api.del(`/api/labels/${l.id}`))
  }
</script>

<div class="lists" bind:this={box}>
  {#each labelState.lists as s (s.key)}
    <div>
      <h3>{s.name}</h3>
      <ul>
        {#each s.labels as l, i (l.id)}
          <li>
            <i style:background={labelColor(l)}></i><span class="clip">{l.name}</span>
            <span class="num faint">{l.tracks.toLocaleString()}</span>
            <span class="tools">
              <button class="icon" disabled={!i} aria-label="Move {l.name} up" onclick={() => change(api.patch(`/api/labels/${l.id}`, { move: -1 }))}><ArrowUp size={13} /></button>
              <button class="icon" disabled={i === s.labels.length - 1} aria-label="Move {l.name} down" onclick={() => change(api.patch(`/api/labels/${l.id}`, { move: 1 }))}><ArrowDown size={13} /></button>
              <button class="icon" aria-label="Rename {l.name}" onclick={() => rename(l)}><Pencil size={13} /></button>
              <button class="icon" aria-label="Delete {l.name}" onclick={() => remove(l)}><Trash2 size={13} /></button>
            </span>
          </li>
        {/each}
      </ul>
      <button class="small" onclick={() => add(s)}><Plus size={13} /> Add</button>
    </div>
  {/each}
</div>

<style>
  .lists {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s-8);
  }
  h3 {
    margin: 0 0 var(--s-3);
  }
  ul {
    list-style: none;
    margin: 0 0 var(--s-4);
    padding: 0;
  }
  li {
    display: grid;
    grid-template-columns: 8px minmax(0, 1fr) auto auto;
    align-items: center;
    gap: var(--s-4);
    min-height: 28px;
    border-bottom: 1px solid var(--border);
  }
  i {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .tools {
    display: flex;
  }
  .tools button {
    width: 28px;
  }
</style>
