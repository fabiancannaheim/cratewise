<script lang="ts" module>
  import type { Component } from 'svelte'

  /** Where a menu opens for a button: just below it. */
  export function below(e: MouseEvent): { x: number; y: number } {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
    return { x: r.left, y: r.bottom + 4 }
  }

  export type MenuItem =
    | {
        label: string
        icon?: Component<{ size?: number }>
        onclick: () => void
        disabled?: boolean
        danger?: boolean
        hint?: string
      }
    | 'separator'
</script>

<script lang="ts">
  // A small floating menu (right-click menus). Closes on Escape, a click outside, or
  // after choosing an item. Arrow keys move between items.
  import { onDestroy, onMount, tick } from 'svelte'

  let { x, y, items, onclose }: { x: number; y: number; items: MenuItem[]; onclose: () => void } = $props()

  let el: HTMLDivElement
  let pos = $state({ left: 0, top: 0 })

  const before = document.activeElement as HTMLElement | null
  onDestroy(() => {
    if (!el || el.contains(document.activeElement) || document.activeElement === document.body) before?.focus?.({ preventScroll: true })
  })

  onMount(async () => {
    pos = { left: x, top: y }
    await tick()
    // Keep it inside the window.
    const r = el.getBoundingClientRect()
    pos = {
      left: Math.min(x, window.innerWidth - r.width - 8),
      top: Math.min(y, window.innerHeight - r.height - 8),
    }
    el.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
  })

  function key(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.preventDefault()
      onclose()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const buttons = [...el.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')]
      const i = buttons.indexOf(document.activeElement as HTMLButtonElement)
      const next = e.key === 'ArrowDown' ? i + 1 : i - 1
      buttons[(next + buttons.length) % buttons.length]?.focus()
    }
  }
</script>

<svelte:window
  onpointerdown={(e) => !el?.contains(e.target as Node) && onclose()}
  onblur={onclose}
  onresize={onclose}
/>

<!-- svelte-ignore a11y_interactive_supports_focus -->
<div class="menu" role="menu" bind:this={el} style:left="{pos.left}px" style:top="{pos.top}px" onkeydown={key}>
  {#each items as item, i (i)}
    {#if item === 'separator'}
      <div class="sep"></div>
    {:else}
      <button
        role="menuitem"
        class={{ danger: item.danger }}
        disabled={item.disabled}
        onclick={() => {
          onclose()
          item.onclick()
        }}
      >
        <span class="icon">{#if item.icon}<item.icon size={15} />{/if}</span>
        <span class="label">{item.label}</span>
        {#if item.hint}<kbd>{item.hint}</kbd>{/if}
      </button>
    {/if}
  {/each}
</div>

<style>
  .menu {
    position: fixed;
    z-index: 60;
    min-width: 210px;
    padding: var(--s-2);
    border-radius: var(--radius-lg);
    background: var(--surface-2);
    border: 1px solid var(--border-strong);
    box-shadow: var(--shadow);
    animation: cw-fade-in var(--fast) var(--ease);
  }
  button {
    display: flex;
    width: 100%;
    justify-content: flex-start;
    gap: var(--s-4);
    padding: var(--s-3) var(--s-4);
    border: none;
    background: none;
    border-radius: var(--radius);
    font-weight: 500;
  }
  button:hover:not(:disabled),
  button:focus-visible {
    background: var(--surface-4);
    outline: none;
  }
  .icon {
    width: 16px;
    display: flex;
    color: var(--muted);
  }
  .label {
    flex: 1;
    text-align: left;
  }
  .danger,
  .danger .icon {
    color: var(--bad);
  }
  .sep {
    height: 1px;
    margin: var(--s-2) var(--s-3);
    background: var(--border);
  }
</style>
