<script lang="ts">
  // The genre tree as an editable outline (PLAN_GENRES.md 7.2). Drag a genre onto
  // another to move it there; hold Ctrl (⌘) while dropping to add a second parent
  // instead. A change that would make a loop is refused with the path explained.
  import { ChevronDown, ChevronRight, GitMerge, Link2, Pencil, Plus, Trash2, X } from '@lucide/svelte'
  import { api } from '../lib/api'
  import { familySlots, genreChange, genreState, seriesColor, slotOf, type GenreNode, type GenreTree } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import GenrePicker from './GenrePicker.svelte'

  let { tree }: { tree: GenreTree } = $props()

  // svelte-ignore state_referenced_locally
  let open = $state(new Set<number>(tree.nodes.filter((n) => !n.parents.length && n.tracks).map((n) => n.id)))
  let editing = $state<number | null>(null)
  let draft = $state('')
  let panel = $state<{ id: number; kind: 'alias' | 'child' | 'parent' | 'merge' | 'delete' } | null>(null)
  let aliasDraft = $state('')
  let dragging = $state<{ id: number; from: number | null } | null>(null)
  let dropOn = $state<number | null>(null)
  let filter = $state('')
  let used = $state(false) // only genres with songs

  const byId = $derived(genreState.byId)
  const rootNodes = $derived(
    tree.nodes.filter((n) => !n.parents.length && (!used || n.tracks > 0)).sort((a, b) => b.tracks - a.tracks || a.name.localeCompare(b.name)),
  )
  const slots = $derived(familySlots(tree, byId))
  const colour = (id: number) => {
    const s = slotOf(id, slots, byId)
    return s < 0 ? 'var(--series-other)' : seriesColor(s)
  }
  const most = $derived(Math.max(1, ...tree.nodes.map((n) => n.tracks)))
  const matches = $derived.by(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return null
    const hit = new Set<number>()
    for (const n of tree.nodes)
      if (n.name.toLowerCase().includes(q) || n.aliases.some((a) => a.toLowerCase().includes(q))) hit.add(n.id)
    return hit
  })
  // While filtering, show every ancestor of a match.
  const visible = $derived.by(() => {
    if (!matches) return null
    const v = new Set<number>()
    const up = (id: number) => {
      if (v.has(id)) return
      v.add(id)
      for (const p of byId.get(id)?.parents ?? []) up(p)
    }
    matches.forEach(up)
    return v
  })

  function kids(n: GenreNode): GenreNode[] {
    return n.children
      .map((c) => byId.get(c))
      .filter((c): c is GenreNode => !!c && (!visible || visible.has(c.id)) && (!used || !!visible || c.tracks > 0))
      .sort((a, b) => b.tracks - a.tracks || a.name.localeCompare(b.name))
  }

  function toggle(id: number) {
    const s = new Set(open)
    if (s.has(id)) s.delete(id)
    else s.add(id)
    open = s
  }

  function expandAll() {
    open = new Set(tree.nodes.filter((n) => n.children.length).map((n) => n.id))
  }

  async function rename(n: GenreNode) {
    const name = draft.trim()
    editing = null
    if (!name || name === n.name) return
    await genreChange(() => api.patch(`/api/genres/${n.id}`, { name }), `Renamed to ${name}. “${n.name}” stays as another name, so old tags still map.`)
  }

  async function addChild(parent: GenreNode, name: string) {
    panel = null
    const r = await genreChange(() => api.post<{ id: number }>('/api/genres', { name, parents: [parent.id] }), `Added ${name} under ${parent.name}.`)
    if (r) open = new Set([...open, parent.id])
  }

  async function addRoot(name: string) {
    await genreChange(() => api.post('/api/genres', { name, parents: [] }), `Added ${name}.`)
  }

  async function addAlias(n: GenreNode) {
    const alias = aliasDraft.trim()
    aliasDraft = ''
    if (alias) await genreChange(() => api.post(`/api/genres/${n.id}/aliases`, { alias }))
  }

  async function dropTo(target: GenreNode, e: DragEvent) {
    const d = dragging
    dragging = null
    dropOn = null
    if (!d || d.id === target.id) return
    const n = byId.get(d.id)
    if (!n) return
    const addOnly = e.ctrlKey || e.metaKey || d.from === null
    if (addOnly) {
      await genreChange(() => api.post(`/api/genres/${d.id}/parents/${target.id}`), `${n.name} is now also under ${target.name}.`)
    } else {
      await genreChange(
        () => api.post(`/api/genres/${d.id}/move`, { old_parent: d.from, new_parent: target.id }),
        `Moved ${n.name} under ${target.name}.`,
      )
    }
    open = new Set([...open, target.id])
  }

  async function makeTop(e: DragEvent) {
    e.preventDefault()
    const d = dragging
    dragging = null
    dropOn = null
    if (!d || d.from === null) return
    const n = byId.get(d.id)
    await genreChange(() => api.post(`/api/genres/${d.id}/move`, { old_parent: d.from, new_parent: null }), `${n?.name} is now a top-level genre.`)
  }
</script>

<div class="bar">
  <input class="filter" bind:value={filter} placeholder="Filter genres…" aria-label="Filter genres" />
  <label class="used"><input type="checkbox" class="switch" bind:checked={used} /> Only genres with songs</label>
  <button class="small" onclick={expandAll}>Expand all</button>
  <button class="small" onclick={() => (open = new Set())}>Collapse all</button>
  <span class="spacer"></span>
  <div class="newroot"><GenrePicker label="New top-level genre" placeholder="+ New top-level genre…" onpick={() => {}} oncreate={addRoot} exclude={tree.nodes.map((n) => n.id)} /></div>
</div>
<p class="faint small hint">
  Drag a genre onto another to move it there; hold Ctrl while dropping to add a second parent instead.
  {#if dragging && dragging.from !== null}Drop here to make it top-level:{/if}
</p>
{#if dragging && dragging.from !== null}
  <div class="toplevel" role="region" aria-label="Drop to make top-level" ondragover={(e) => e.preventDefault()} ondrop={makeTop}>Make it a top-level genre</div>
{/if}

<div class="row columns" aria-hidden="true"><span class="spacer"></span><span class="num">Songs</span><span class="num">Direct</span><span class="actspace"></span></div>
<ul class="tree" role="tree" aria-label="Genre tree">
  {#each rootNodes.filter((n) => !visible || visible.has(n.id)) as n (n.id)}
    {@render node(n, null, 0)}
  {/each}
</ul>

{#snippet node(n: GenreNode, parent: GenreNode | null, depth: number)}
  <li role="treeitem" aria-expanded={n.children.length ? open.has(n.id) || !!visible : undefined} aria-selected="false">
    <div
      class={['row', { drop: dropOn === n.id, hit: matches?.has(n.id), none: !n.tracks }]}
      style:padding-left={`${depth * 1.25 + 0.25}rem`}
      draggable="true"
      role="group"
      aria-label={n.name}
      ondragstart={(e) => {
        dragging = { id: n.id, from: parent?.id ?? null }
        e.dataTransfer?.setData('text/plain', String(n.id))
      }}
      ondragend={() => {
        dragging = null
        dropOn = null
      }}
      ondragover={(e) => {
        if (dragging && dragging.id !== n.id) {
          e.preventDefault()
          dropOn = n.id
        }
      }}
      ondragleave={() => dropOn === n.id && (dropOn = null)}
      ondrop={(e) => {
        e.preventDefault()
        dropTo(n, e)
      }}
    >
      {#if n.children.length}
        <button class="icon tiny" onclick={() => toggle(n.id)} aria-label={open.has(n.id) ? `Collapse ${n.name}` : `Expand ${n.name}`}>
          {#if open.has(n.id) || visible}<ChevronDown size={14} />{:else}<ChevronRight size={14} />{/if}
        </button>
      {:else}<span class="tiny-space"></span>{/if}
      {#if editing === n.id}
        <!-- svelte-ignore a11y_autofocus -->
        <input
          class="rename"
          bind:value={draft}
          aria-label={`New name for ${n.name}`}
          autofocus
          onkeydown={(e) => {
            if (e.key === 'Enter') rename(n)
            if (e.key === 'Escape') {
              e.stopPropagation()
              editing = null
            }
          }}
          onblur={() => rename(n)}
        />
      {:else}
        <a class="name" href={href('genres', { g: n.id })}>{n.name}</a>
      {/if}
      {#if n.parents.length > 1}
        <span class="also faint small" title={`Also under ${n.parents.filter((p) => p !== parent?.id).map((p) => byId.get(p)?.name).join(', ')}`}
          ><Link2 size={12} /> also under {n.parents
            .filter((p) => p !== parent?.id)
            .map((p) => byId.get(p)?.name)
            .join(', ')}</span
        >
      {/if}
      {#if parent && n.redundant_parents.includes(parent.id)}
        <span class="warn small" title="This genre is already below it through another parent; this link changes nothing.">redundant</span>
      {/if}
      {#each n.aliases.slice(0, 2) as a (a)}<span class="chip">{a}</span>{/each}
      {#if n.aliases.length > 2}<span class="faint small" title={n.aliases.slice(2).join(', ')}>+{n.aliases.length - 2}</span>{/if}
      {#if n.bpm_hint}<span class="faint small">{n.bpm_hint[0]}–{n.bpm_hint[1]} BPM</span>{/if}
      <span class="spacer"></span>
      <span class="weight" aria-hidden="true"><i style:width="{(100 * n.tracks) / most}%" style:background={colour(n.id)}></i></span>
      <span class="num muted" title="Songs in this genre or below it">{n.tracks.toLocaleString()}</span>
      <span class="num faint" title="Songs directly in this genre">{n.direct.toLocaleString()}</span>
      <span class="acts">
        <button class="icon tiny" title="Rename" aria-label={`Rename ${n.name}`} onclick={() => ((editing = n.id), (draft = n.name))}><Pencil size={13} /></button>
        <button class="icon tiny" title="Add a genre below" aria-label={`Add a genre below ${n.name}`} onclick={() => (panel = { id: n.id, kind: 'child' })}><Plus size={14} /></button>
        <button class="icon tiny" title="Other names, parents" aria-label={`Other names and parents of ${n.name}`} onclick={() => (panel = { id: n.id, kind: 'alias' })}><Link2 size={13} /></button>
        <button class="icon tiny" title="Merge into another genre" aria-label={`Merge ${n.name} into another genre`} onclick={() => (panel = { id: n.id, kind: 'merge' })}><GitMerge size={13} /></button>
        <button class="icon tiny danger" title="Delete" aria-label={`Delete ${n.name}`} onclick={() => (panel = { id: n.id, kind: 'delete' })}><Trash2 size={13} /></button>
      </span>
    </div>
    {#if panel?.id === n.id}
      <div class="panel card" style:margin-left={`${depth * 1.25 + 1.8}rem`}>
        {#if panel.kind === 'child'}
          <GenrePicker label={`New genre below ${n.name}`} placeholder="Name of the new genre (or pick one to put here)…" autofocus exclude={[n.id]}
            onpick={(g) => {
              panel = null
              genreChange(() => api.post(`/api/genres/${g.id}/parents/${n.id}`), `${g.name} is now also under ${n.name}.`)
            }}
            oncreate={(name) => addChild(n, name)} />
        {:else if panel.kind === 'alias'}
          <div class="line">
            <strong class="small">Other names</strong>
            {#each n.aliases as a (a)}
              <span class="chip">{a} <button class="icon tiny" aria-label={`Remove the name ${a}`} onclick={() => genreChange(() => api.del(`/api/genres/${n.id}/aliases?alias=${encodeURIComponent(a)}`))}><X size={11} /></button></span>
            {/each}
            <input bind:value={aliasDraft} placeholder="Add another name…" aria-label={`Add another name for ${n.name}`} onkeydown={(e) => e.key === 'Enter' && addAlias(n)} />
          </div>
          <div class="line">
            <strong class="small">Parents</strong>
            {#each n.parents as p (p)}
              <span class="chip">{byId.get(p)?.name} <button class="icon tiny" aria-label={`Remove parent ${byId.get(p)?.name}`} onclick={() => genreChange(() => api.del(`/api/genres/${n.id}/parents/${p}`))}><X size={11} /></button></span>
            {:else}<span class="faint small">none (top level)</span>{/each}
            <div class="pick"><GenrePicker label={`Add a parent to ${n.name}`} placeholder="Add a parent…" exclude={[n.id, ...n.parents]} onpick={(g) => genreChange(() => api.post(`/api/genres/${n.id}/parents/${g.id}`), `${n.name} is now also under ${g.name}.`)} /></div>
          </div>
          <button class="small" onclick={() => (panel = null)}>Done</button>
        {:else if panel.kind === 'merge'}
          <p class="small">Merge <strong>{n.name}</strong> into… Its tracks, other names, mappings and sub-genres move there; “{n.name}” stays as another name.</p>
          <GenrePicker label="Merge into" autofocus exclude={[n.id]} onpick={(g) => { panel = null; genreChange(() => api.post(`/api/genres/${n.id}/merge`, { into: g.id }), `Merged ${n.name} into ${g.name}.`) }} />
        {:else if panel.kind === 'delete'}
          <p class="small">
            Delete <strong>{n.name}</strong>? Its sub-genres move up to {n.parents.length ? n.parents.map((p) => byId.get(p)?.name).join(' and ') : 'the top level'}. Names mapped to it show up as unmapped again.
          </p>
          <div class="line">
            <button class="small danger" onclick={() => { panel = null; genreChange(() => api.del(`/api/genres/${n.id}?tracks=up`), `Deleted ${n.name}.`) }}>Delete; tracks you set move up</button>
            <button class="small" onclick={() => { panel = null; genreChange(() => api.del(`/api/genres/${n.id}?tracks=drop`), `Deleted ${n.name}.`) }}>Delete; forget what you set</button>
            <button class="small link" onclick={() => (panel = null)}>Cancel</button>
          </div>
        {/if}
      </div>
    {/if}
    {#if n.children.length && (open.has(n.id) || visible)}
      <ul role="group">
        {#each kids(n) as c (c.id)}
          {@render node(c, n, depth + 1)}
        {/each}
      </ul>
    {/if}
  </li>
{/snippet}

<style>
  .bar {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
  }
  .used {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    margin: 0 var(--s-4);
  }
  .filter {
    width: 14rem;
  }
  .newroot {
    width: 16rem;
  }
  .spacer {
    flex: 1;
  }
  .hint {
    margin: var(--s-3) 0;
  }
  .toplevel {
    border: 1px dashed var(--accent);
    border-radius: var(--radius);
    padding: var(--s-3);
    text-align: center;
    color: var(--accent);
    margin-bottom: var(--s-3);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    padding: var(--s-1) var(--s-3);
    border-radius: var(--radius);
    min-height: 2rem;
  }
  .row:hover {
    background: var(--surface-2);
  }
  .row.drop {
    background: color-mix(in srgb, var(--accent) 18%, transparent);
    outline: 1px dashed var(--accent);
  }
  .row.hit .name {
    color: var(--accent);
  }
  .none .name {
    color: var(--muted);
    font-weight: 400;
  }
  .columns {
    min-height: 0;
    color: var(--faint);
  }
  .columns:hover {
    background: none;
  }
  .actspace {
    width: 128px;
    flex: none;
  }
  .name {
    color: var(--text);
    font-weight: 500;
    text-decoration: none;
  }
  .name:hover {
    text-decoration: underline;
  }
  .rename {
    width: 14rem;
  }
  .tiny {
    width: 1.5rem;
    height: 1.5rem;
  }
  .tiny-space {
    width: 1.5rem;
    flex: none;
  }
  .chip {
    font-size: var(--t-2);
    padding: 0 var(--s-3);
    border-radius: var(--r-full);
    background: var(--surface-3);
    color: var(--muted);
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
  }
  .also {
    display: inline-flex;
    gap: var(--s-1);
    align-items: center;
  }
  .warn {
    color: var(--warn);
  }
  .weight {
    width: 180px;
    flex: none;
  }
  .weight i {
    display: block;
    height: 6px;
    min-width: 0;
    border-radius: var(--radius-sm);
  }
  .num {
    width: 72px;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .acts {
    width: 128px;
    flex: none;
    justify-content: flex-end;
    display: inline-flex;
    gap: var(--s-1);
    opacity: 0;
  }
  .row:hover .acts,
  .row:focus-within .acts {
    opacity: 1;
  }
  .panel {
    padding: var(--s-4) var(--s-5);
    margin: var(--s-1) 0 var(--s-3);
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    max-width: 42rem;
  }
  .line {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
  }
  .pick {
    width: 14rem;
  }
  p {
    margin: 0;
  }
  @media (hover: none) {
    .acts {
      opacity: 1;
    }
  }
</style>
