<script lang="ts">
  // A part of a page that folds: title, how many are inside, actions on the right. It stays
  // the way it was left (`id`). Everything that can get long sits in one of these.
  import { ChevronRight } from '@lucide/svelte'
  import type { Snippet } from 'svelte'
  import { remember, remembered } from '../lib/folds.svelte'

  let {
    id,
    title,
    count,
    note,
    start = true,
    force = false,
    actions,
    children,
  }: {
    id: string
    title: string
    count?: number | null
    /** A few words beside the title, e.g. what is inside while it is shut. */
    note?: string | null
    /** Open the first time. */
    start?: boolean
    /** Open now, whatever was remembered (while searching). */
    force?: boolean
    actions?: Snippet
    children: Snippet
  } = $props()

  const open = $derived(force || remembered(id, start))
</script>

<section>
  <div class="head">
    <h2>
      <button aria-expanded={open} disabled={force} onclick={() => remember(id, !open)}>
        <span class={['chev', { open }]}><ChevronRight size={16} /></span>
        {title}
        {#if count != null}<span class="n">{count.toLocaleString()}</span>{/if}
      </button>
    </h2>
    {#if note}<span class="note">{note}</span>{/if}
    {#if actions && open}<div class="actions">{@render actions()}</div>{/if}
  </div>
  {#if open}<div class="body">{@render children()}</div>{/if}
</section>

<style>
  section {
    margin-bottom: var(--s-5);
  }
  .head {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  h2 button {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    margin-left: calc(var(--s-2) * -1);
    padding: 0 var(--s-3) 0 var(--s-2);
    background: none;
    font: inherit;
    color: inherit;
  }
  h2 button:hover:not(:disabled) {
    background: var(--surface-2);
  }
  h2 button:disabled {
    opacity: 1;
  }
  .chev {
    display: inline-flex;
    color: var(--muted);
    transition: transform var(--fast) var(--ease);
  }
  .open {
    transform: rotate(90deg);
  }
  .n {
    color: var(--muted);
    font-size: var(--t-3);
    font-weight: 400;
    font-variant-numeric: tabular-nums;
  }
  .note {
    overflow: hidden;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .actions {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin-left: auto;
  }
  .body {
    padding-top: var(--s-4);
  }
</style>
