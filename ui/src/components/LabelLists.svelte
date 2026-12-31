<script lang="ts">
  // Settings → Moods and set roles: the lists, yours to change.
  import { ArrowDown, ArrowUp, Ellipsis, Pencil, Plus, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { labelColor, labelState, loadLabels, type Label, type LabelList } from '../lib/labels.svelte'
  import { toast } from '../lib/toast.svelte'
  import Menu, { below, type MenuItem } from './Menu.svelte'

  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  const changes = (l: Label, i: number, n: number): MenuItem[] => [
    { label: 'Rename…', icon: Pencil, onclick: () => rename(l) },
    { label: 'Move up', icon: ArrowUp, disabled: !i, onclick: () => change(api.patch(`/api/labels/${l.id}`, { move: -1 })) },
    { label: 'Move down', icon: ArrowDown, disabled: i === n - 1, onclick: () => change(api.patch(`/api/labels/${l.id}`, { move: 1 })) },
    'separator',
    { label: 'Delete…', icon: Trash2, danger: true, onclick: () => remove(l) },
  ]

  onMount(() => {
    loadLabels(true)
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
    const text = l.own ? `You set it on ${l.own.toLocaleString()} ${l.own === 1 ? 'song' : 'songs'}. That is lost, and can't be undone.` : 'No song loses anything you set yourself.'
    if (await ask({ title: `Delete “${l.name}”?`, text, action: 'Delete', danger: true })) await change(api.del(`/api/labels/${l.id}`))
  }
</script>

{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
<div class="lists">
  {#each labelState.lists as s (s.key)}
    <div>
      <h2>{s.name}</h2>
      <ul>
        {#each s.labels as l, i (l.id)}
          <li>
            <i style:background={labelColor(l)}></i><span class="clip">{l.name}</span>
            <span class="num faint">{l.tracks.toLocaleString()}</span>
            <button class="icon" aria-haspopup="menu" title="Change…" aria-label="Change {l.name}" onclick={(e) => (menu = { ...below(e), items: changes(l, i, s.labels.length) })}><Ellipsis size={16} /></button>
          </li>
        {/each}
      </ul>
      {#if s.key === 'own' && !s.labels.length}<p class="faint small">Your own words for what you hear, like “organic”.</p>{/if}
      <button class="small" onclick={() => add(s)}><Plus size={13} /> Add</button>
    </div>
  {/each}
</div>

<style>
  .lists {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr));
    gap: var(--s-8);
  }
  h2 {
    font-size: var(--t-3);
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
    min-height: var(--control);
    border-bottom: 1px solid var(--border);
  }
  i {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
</style>
