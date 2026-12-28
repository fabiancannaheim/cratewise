<script lang="ts">
  // A key as a small coloured chip: colour for the eye, text for certainty (and for
  // colour-blind users). Shown in the user's key notation.
  import { keyColor, showKey } from '../lib/keys'

  let { code, size = 'md' }: { code: string | null | undefined; size?: 'sm' | 'md' } = $props()
  const color = $derived(keyColor(code))
</script>

{#if code}
  <span class={['key', size]} style:--k={color ?? 'var(--muted)'} title="Key {code}">{showKey(code)}</span>
{/if}

<style>
  /* The key in its colour. In running lists only the text, elsewhere on a quiet ground. */
  .key {
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    color: color-mix(in oklab, var(--k) 88%, white);
  }
  :global([data-theme='light']) .key {
    color: color-mix(in oklab, var(--k) 58%, black);
  }
  .md {
    display: inline-flex;
    justify-content: center;
    min-width: 34px;
    padding: 0 var(--s-3);
    line-height: 1.6;
    border-radius: var(--radius-sm);
    /* Its own ground, not see-through: as easy to read on a highlighted row. */
    background: color-mix(in oklab, var(--k) 16%, var(--surface));
  }
</style>
