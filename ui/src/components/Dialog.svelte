<script lang="ts">
  // Every dialog: dimmed page, title, content, buttons. Escape or a click outside closes it,
  // Tab stays inside, and the focus goes back to where it was.
  import { onMount, type Snippet } from 'svelte'

  let {
    title,
    width = '26rem',
    onclose,
    children,
    buttons,
  }: { title: string; width?: string; onclose: () => void; children: Snippet; buttons?: Snippet } = $props()

  const uid = $props.id()
  let el: HTMLDivElement

  onMount(() => {
    const before = document.activeElement as HTMLElement | null
    const first = el.querySelector<HTMLElement>('[data-autofocus], input:not(:disabled), textarea, .buttons .primary, button')
    first?.focus()
    return () => before?.focus?.()
  })

  function keydown(e: KeyboardEvent) {
    if (e.defaultPrevented) return
    if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      onclose()
    } else if (e.key === 'Tab') {
      const all = [...el.querySelectorAll<HTMLElement>('button, a[href], input, textarea, [tabindex="0"]')].filter(
        (x) => !x.hasAttribute('disabled') && x.offsetParent,
      )
      const last = all.at(-1)
      if (document.activeElement?.contains(el)) (e.preventDefault(), all[0]?.focus())
      else if (e.shiftKey && document.activeElement === all[0]) (e.preventDefault(), last?.focus())
      else if (!e.shiftKey && document.activeElement === last) (e.preventDefault(), all[0]?.focus())
    }
  }
</script>

<!-- A button that was just used may be gone now, or a click on the text moved the focus to the
     page around the dialog: keys still work. -->
<svelte:window onkeydown={(e) => document.activeElement?.contains(el) && keydown(e)} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onkeydown={keydown} onpointerdown={(e) => e.target === e.currentTarget && onclose()}>
  <div class="dialog float" role="dialog" aria-modal="true" aria-labelledby={uid} style:max-width={width} bind:this={el}>
    <h2 id={uid}>{title}</h2>
    {@render children()}
    {#if buttons}<div class="buttons">{@render buttons()}</div>{/if}
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 70;
    display: grid;
    place-items: center;
    padding: var(--s-7);
    background: var(--scrim);
    animation: cw-fade-in var(--fast) var(--ease);
  }
  .dialog {
    width: 100%;
    max-height: 100%;
    overflow: auto;
    padding: var(--s-7);
    animation: cw-rise var(--slow) var(--ease);
  }
  h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-6);
  }
  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-4);
    margin-top: var(--s-7);
  }
</style>
