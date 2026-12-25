<script lang="ts">
  // Type-ahead over the own genres (names and aliases). Enter picks the first match.
  import { onMount } from 'svelte'
  import { genreState, loadGenres, pathOf, searchGenres, type GenreNode } from '../lib/genres.svelte'

  let {
    onpick,
    placeholder = 'Find a genre…',
    exclude = [],
    autofocus = false,
    label = 'Genre',
    oncreate,
  }: {
    onpick: (g: GenreNode) => void
    placeholder?: string
    exclude?: number[]
    autofocus?: boolean
    label?: string
    oncreate?: (name: string) => void
  } = $props()

  let text = $state('')
  let active = $state(0)
  let open = $state(false)
  let input: HTMLInputElement | undefined = $state()
  const uid = `gp-${Math.random().toString(36).slice(2, 8)}`

  onMount(() => {
    loadGenres()
    if (autofocus) input?.focus()
  })

  const hits = $derived(
    genreState.tree ? searchGenres(genreState.tree, text).filter((h) => !exclude.includes(h.node.id)) : [],
  )
  const exact = $derived(hits.some((h) => h.node.name.toLowerCase() === text.trim().toLowerCase()))

  function pick(g: GenreNode) {
    onpick(g)
    text = ''
    active = 0
    open = false
  }

  function keydown(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      active = Math.min(active + 1, hits.length - 1)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      active = Math.max(active - 1, 0)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (hits[active]) pick(hits[active].node)
      else if (oncreate && text.trim()) {
        oncreate(text.trim())
        text = ''
      }
    } else if (e.key === 'Escape' && text) {
      e.stopPropagation()
      text = ''
    }
  }

  function trail(g: GenreNode): string {
    return pathOf(g.id, genreState.byId)
      .slice(0, -1)
      .map((n) => n.name)
      .join(' › ')
  }
</script>

<div class="picker">
  <input
    bind:this={input}
    bind:value={text}
    {placeholder}
    aria-label={label}
    role="combobox"
    aria-expanded={open && text.length > 0}
    aria-controls={uid}
    aria-autocomplete="list"
    aria-activedescendant={hits[active] ? `${uid}-${hits[active].node.id}` : undefined}
    oninput={() => {
      open = true
      active = 0
    }}
    onfocus={() => (open = true)}
    onblur={() => setTimeout(() => (open = false), 150)}
    onkeydown={keydown}
  />
  {#if open && text.trim()}
    <ul class="list card" id={uid} role="listbox" aria-label="Matching genres">
      {#each hits as h, i (h.node.id)}
        <li
          id={`${uid}-${h.node.id}`}
          role="option"
          aria-selected={i === active}
          class={{ active: i === active }}
          onmousedown={(e) => {
            e.preventDefault()
            pick(h.node)
          }}
        >
          <span class="name">{h.node.name}</span>
          {#if h.via}<span class="muted small">“{h.via}”</span>{/if}
          <span class="spacer"></span>
          <span class="muted small">{trail(h.node)}</span>
        </li>
      {/each}
      {#if oncreate && text.trim() && !exact}
        <li
          role="option"
          aria-selected={!hits.length}
          class={['create', { active: !hits.length }]}
          onmousedown={(e) => {
            e.preventDefault()
            oncreate(text.trim())
            text = ''
          }}
        >
          + New genre “{text.trim()}”
        </li>
      {:else if !hits.length}
        <li class="faint small none" role="option" aria-selected="false" aria-disabled="true">No genre called that</li>
      {/if}
    </ul>
  {/if}
</div>

<style>
  .picker {
    position: relative;
  }
  input {
    width: 100%;
  }
  .list {
    position: absolute;
    z-index: 30;
    left: 0;
    right: 0;
    top: calc(100% + 4px);
    margin: 0;
    padding: 0.25rem;
    list-style: none;
    max-height: 18rem;
    overflow: auto;
    min-width: 16rem;
  }
  li {
    display: flex;
    gap: 0.5rem;
    align-items: baseline;
    padding: 0.35rem 0.5rem;
    border-radius: 6px;
    cursor: pointer;
  }
  li.active {
    background: var(--surface-3);
  }
  .spacer {
    flex: 1;
  }
  .small {
    font-size: 0.75rem;
  }
  .create {
    color: var(--accent);
  }
  .none {
    cursor: default;
  }
</style>
