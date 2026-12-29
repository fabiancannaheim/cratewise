<script lang="ts" generics="T extends string">
  // One value from a list, drawn by us. Keyboard: arrows, Home / End, first letters, Enter,
  // Escape. Options of one `group` stand together under its name. `filter` adds a box to type in, for long lists (record labels).
  import { Check, ChevronDown } from '@lucide/svelte'
  import { tick } from 'svelte'

  type Option = { value: T; label: string; hint?: string; group?: string }
  let {
    value,
    options,
    onchange,
    label,
    filter = false,
    wide = false,
    placeholder = '',
  }: {
    value: T
    options: Option[]
    onchange: (v: T) => void
    label: string
    filter?: boolean
    wide?: boolean
    placeholder?: string
  } = $props()

  const uid = $props.id()
  let open = $state(false)
  let active = $state(0)
  let find = $state('')
  let box = $state({ left: 0, top: 0, width: 0, up: false })
  let button: HTMLButtonElement
  let list: HTMLDivElement | undefined = $state()
  let input: HTMLInputElement | undefined = $state()

  const shown = $derived(
    find ? options.filter((o) => o.label.toLowerCase().includes(find.toLowerCase())) : options,
  )
  const current = $derived(options.find((o) => o.value === value))

  async function show() {
    const r = button.getBoundingClientRect()
    const up = r.bottom + 260 > window.innerHeight && r.top > 260
    box = { left: r.left, top: up ? r.top - 4 : r.bottom + 4, width: r.width, up }
    find = ''
    active = Math.max(0, options.findIndex((o) => o.value === value))
    open = true
    await tick()
    ;(input ?? list)?.focus()
    scroll()
  }
  function hide(focus = true) {
    open = false
    if (focus) button.focus()
  }
  function pick(o: Option | undefined) {
    if (!o) return
    hide()
    if (o.value !== value) onchange(o.value)
  }
  function scroll() {
    list?.querySelector(`[data-i="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }
  function keydown(e: KeyboardEvent) {
    const to: Record<string, number> = { ArrowDown: active + 1, ArrowUp: active - 1, Home: 0, End: shown.length - 1 }
    if (e.key in to) active = Math.max(0, Math.min(shown.length - 1, to[e.key]))
    else if (e.key === 'Enter' || (e.key === ' ' && !filter)) pick(shown[active])
    else if (e.key === 'Escape') hide()
    else if (e.key === 'Tab') return hide(false)
    else if (!filter && e.key.length === 1) {
      const i = shown.findIndex((o) => o.label.toLowerCase().startsWith(e.key.toLowerCase()))
      if (i >= 0) active = i
    } else return
    e.preventDefault()
    e.stopPropagation()
    tick().then(scroll)
  }
</script>

<svelte:window onresize={() => (open = false)} />

<button
  bind:this={button}
  type="button"
  class={['select', { wide }]}
  role="combobox"
  aria-haspopup="listbox"
  aria-expanded={open}
  aria-controls={uid}
  aria-label="{label}: {current?.label ?? placeholder}"
  onclick={() => (open ? hide() : show())}
  onkeydown={(e) => !open && ['ArrowDown', 'ArrowUp'].includes(e.key) && (e.preventDefault(), show())}
>
  <span class={['clip', { faint: !current }]}>{current?.label ?? placeholder}</span>
  <ChevronDown size={13} />
</button>

{#if open}
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="away" onpointerdown={() => hide(false)}></div>
  <div
    class={['pop float', { up: box.up }]}
    style:left="{box.left}px"
    style:top="{box.top}px"
    style:min-width="{box.width}px"
  >
    {#if filter}
      <input
        bind:this={input}
        bind:value={find}
        oninput={() => (active = 0)}
        onkeydown={keydown}
        aria-label="Find in {label}"
        placeholder="Type to find"
      />
    {/if}
    <div
      id={uid}
      class="list"
      role="listbox"
      tabindex="-1"
      aria-label={label}
      aria-activedescendant="{uid}-{active}"
      bind:this={list}
      onkeydown={keydown}
    >
      {#each shown as o, i (o.value)}
        {#if o.group && o.group !== shown[i - 1]?.group}<div class="group" role="presentation">{o.group}</div>{/if}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div
          id="{uid}-{i}"
          data-i={i}
          role="option"
          tabindex="-1"
          aria-selected={o.value === value}
          class={{ active: i === active }}
          onpointermove={() => (active = i)}
          onclick={() => pick(o)}
        >
          <span class="tick">{#if o.value === value}<Check size={13} />{/if}</span>
          <span class="clip">{o.label}</span>
          {#if o.hint}<span class="hint num">{o.hint}</span>{/if}
        </div>
      {:else}
        <p class="faint">Nothing found</p>
      {/each}
    </div>
  </div>
{/if}

<style>
  .select {
    justify-content: space-between;
    max-width: 260px;
    padding: 0 var(--s-4);
    font-weight: 400;
    background: var(--well);
    border-color: var(--border-strong);
  }
  .select:hover:not(:disabled) {
    background: var(--well);
    border-color: var(--faint);
  }
  .wide {
    width: 100%;
    max-width: none;
  }
  .away {
    position: fixed;
    inset: 0;
    z-index: 89;
  }
  .pop {
    position: fixed;
    z-index: 90;
    max-width: 340px;
    padding: var(--s-2);
    animation: cw-fade-in var(--fast) var(--ease);
  }
  .up {
    transform: translateY(-100%);
  }
  .pop input {
    width: 100%;
    margin-bottom: var(--s-2);
  }
  .list {
    max-height: 250px;
    overflow: auto;
    outline: none;
  }
  .list > .group {
    padding: var(--s-4) var(--s-4) var(--s-2);
    color: var(--muted);
    font-size: var(--t-2);
    font-weight: 600;
  }
  .list > [role='option'] {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
    padding: 0 var(--s-4) 0 var(--s-2);
    border-radius: var(--radius-sm);
    cursor: pointer;
  }
  .active {
    background: var(--surface-4);
  }
  .tick {
    width: 14px;
    display: inline-flex;
    color: var(--accent);
  }
  .hint {
    margin-left: auto;
    color: var(--muted);
  }
  .list p {
    margin: var(--s-4);
  }
</style>
