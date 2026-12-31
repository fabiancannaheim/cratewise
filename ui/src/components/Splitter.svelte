<script lang="ts">
  // The line between two parts of a page. Drag it, or use the arrow keys; a double click puts
  // it back. It stands between the two in the page's grid and sizes the one named by `sizes`.
  import { keepPanes, setPane } from '../lib/panes.svelte'

  let { name, label, sizes, min, rest, alone = false }: {
    name: string
    /** What gets wider or narrower, for screen readers. */
    label: string
    sizes: 'before' | 'after'
    min: number
    /** How much the other side always keeps, in px. */
    rest: number
    /** It stands outside every named area of the page (the menu's), so it gets its own. */
    alone?: boolean
  } = $props()

  const STEP = 24
  let el: HTMLDivElement
  let now = $state(0)
  let most = $state(0)
  let from: { x: number; width: number } | null = $state(null)

  const spot = () => (alone ? el.parentElement! : el)
  const pane = () => (sizes === 'before' ? spot().previousElementSibling : spot().nextElementSibling) as HTMLElement
  const toward = $derived(sizes === 'before' ? 1 : -1)

  function measure() {
    if (!el || !spot().parentElement) return
    now = Math.round(pane()?.getBoundingClientRect().width ?? 0)
    most = Math.max(min, Math.round(spot().parentElement!.clientWidth - rest))
  }
  $effect(() => {
    const watch = new ResizeObserver(measure)
    watch.observe(pane())
    watch.observe(spot().parentElement!)
    return () => watch.disconnect()
  })

  const to = (px: number) => setPane(name, Math.max(min, Math.min(most, px)))

  function down(e: PointerEvent) {
    if (e.button !== 0) return
    e.preventDefault()
    measure()
    from = { x: e.clientX, width: now }
    el.setPointerCapture(e.pointerId)
  }
  function move(e: PointerEvent) {
    if (from && e.clientX !== from.x) to(from.width + (e.clientX - from.x) * toward)
  }
  function up() {
    if (from) keepPanes()
    from = null
  }
  function reset() {
    setPane(name, null)
    keepPanes()
  }
  function keydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.altKey || e.metaKey) return
    const by = { ArrowLeft: -STEP, ArrowRight: STEP }[e.key]
    if (by) to(now + by * toward)
    else if (e.key === 'Home') to(min)
    else if (e.key === 'End') to(most)
    else if (e.key === 'Enter') reset()
    else return
    e.preventDefault()
    e.stopPropagation() // the arrows also move through a playing song
    keepPanes()
  }
</script>

{#if alone}<section class="alone" aria-label={label}>{@render line()}</section>{:else}{@render line()}{/if}

{#snippet line()}
<!-- A separator that can be moved is a control (ARIA: window splitter). -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  bind:this={el}
  class={['splitter', { moving: from }]}
  role="separator"
  tabindex="0"
  aria-orientation="vertical"
  aria-label={label}
  aria-valuenow={now}
  aria-valuemin={min}
  aria-valuemax={most}
  title="Drag to change the width, double-click to reset"
  onpointerdown={down}
  onpointermove={move}
  onpointerup={up}
  onpointercancel={up}
  ondblclick={reset}
  onkeydown={keydown}
></div>
{/snippet}

<style>
  .alone {
    display: contents;
  }
  .splitter {
    position: relative;
    z-index: 5;
    width: 1px;
    background: var(--border);
    cursor: col-resize;
    touch-action: none;
  }
  .splitter::before {
    content: '';
    position: absolute;
    inset: 0 -6px;
  }
  .splitter::after {
    content: '';
    position: absolute;
    inset: 0 -1px;
    background: var(--accent);
    opacity: 0;
    transition: opacity var(--fast);
  }
  .splitter:hover::after,
  .splitter:focus-visible::after,
  .splitter.moving::after {
    opacity: 1;
  }
  .splitter:focus-visible {
    outline: none;
  }
  /* A dialog lies above it, also while the page it belongs to still fades in. */
  :global(body:has([aria-modal='true'])) .splitter {
    pointer-events: none;
  }
</style>
