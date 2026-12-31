<script lang="ts">
  // A button that opens a panel below it. The panel is fixed to the window, so a scrolling
  // or clipped toolbar can't cut it off. Escape or a click outside closes it.
  import { ChevronDown, X } from '@lucide/svelte'
  import { tick, type Snippet } from 'svelte'

  let {
    label,
    empty = label,
    value = '',
    title,
    align = 'left',
    onclear,
    face,
    children,
    icon = false,
  }: {
    label: string
    /** What the button says while nothing is set, e.g. "Any tempo". */
    empty?: string
    /** What is set, e.g. "122–126": the button then becomes a chip with a remove button. */
    value?: string
    title?: string
    align?: 'left' | 'right'
    onclear?: () => void
    face?: Snippet
    children: Snippet<[() => void]>
    icon?: boolean
  } = $props()

  const uid = $props.id()
  let open = $state(false)
  let pos = $state({ left: 0, top: 0 })
  let wrap: HTMLDivElement
  let panel: HTMLDivElement | undefined = $state()

  async function toggle() {
    open = !open
    if (!open) return
    const r = wrap.getBoundingClientRect()
    pos = { left: r.left, top: r.bottom + 6 }
    await tick()
    if (!panel) return
    const w = panel.offsetWidth
    const left = align === 'right' ? r.right - w : r.left
    pos = { left: Math.max(8, Math.min(left, window.innerWidth - w - 8)), top: r.bottom + 6 }
    panel.focus({ preventScroll: true })
  }
  function close(focus = true) {
    open = false
    if (focus) wrap.querySelector('button')?.focus()
  }
  function outside(e: PointerEvent) {
    const t = e.target as Element
    if (open && !wrap.contains(t) && !panel?.contains(t) && !t.closest('.float, .away')) open = false
  }
  function keydown(e: KeyboardEvent) {
    if (open && e.key === 'Escape' && !e.defaultPrevented) {
      e.preventDefault()
      e.stopPropagation()
      close()
    }
  }
</script>

<svelte:window onpointerdown={outside} onkeydowncapture={keydown} onresize={() => (open = false)} />

<div class={['wrap', { set: !!value, open }]} bind:this={wrap}>
  <button
    type="button"
    class={{ icon }}
    aria-haspopup="dialog"
    aria-expanded={open}
    aria-label={value ? `${label} ${value}` : empty}
    title={title ?? (value ? `${label}: ${value}` : undefined)}
    onclick={toggle}
  >
    {#if face}{@render face()}{:else}
      <span class="clip">{#if value}{label} <b>{value}</b>{:else}{empty}{/if}</span>
      {#if !value}<ChevronDown size={12} />{/if}
    {/if}
  </button>
  {#if value && onclear}
    <button type="button" class="clear" aria-label="Remove {label} filter" title="Remove" onclick={() => (onclear(), (open = false))}>
      <X size={12} />
    </button>
  {/if}
</div>

{#if open}
  <div id={uid} class="panel float" role="dialog" tabindex="-1" aria-label={label} bind:this={panel} style:left="{pos.left}px" style:top="{pos.top}px">
    {@render children(() => close())}
  </div>
{/if}

<style>
  .wrap {
    display: inline-flex;
    flex: none;
    border-radius: var(--radius);
  }
  .wrap > button {
    background: none;
    padding: 0 var(--s-4);
    color: var(--muted);
    max-width: 210px;
  }
  .wrap > button.icon {
    padding: 0;
  }
  .wrap > button:hover:not(:disabled),
  .open > button:first-child {
    background: var(--surface-3);
    color: var(--text);
  }
  .set {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 45%, transparent);
  }
  .set > button,
  .set > button:hover:not(:disabled) {
    background: none;
    color: var(--text);
  }
  .set b {
    font-weight: 600;
  }
  .wrap > .clear {
    justify-content: center;
    width: var(--control);
    padding: 0;
    color: var(--text);
  }
  .wrap > .clear:hover:not(:disabled) {
    color: var(--text);
  }
  .panel {
    outline: none;
    position: fixed;
    z-index: 60;
    max-height: calc(100vh - 80px);
    overflow: auto;
    padding: var(--s-6);
    animation: cw-rise var(--fast) var(--ease);
  }
</style>
