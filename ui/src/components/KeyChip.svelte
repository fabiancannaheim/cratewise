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
  .key {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 2.6em;
    padding: 0 0.4em;
    border-radius: 999px;
    font-weight: 640;
    font-variant-numeric: tabular-nums;
    /* a touch lighter than the key colour: readable on selected (tinted) rows too */
    color: color-mix(in oklab, var(--k) 82%, white);
    background: color-mix(in oklab, var(--k) 16%, transparent);
    box-shadow: inset 0 0 0 1px color-mix(in oklab, var(--k) 30%, transparent);
    white-space: nowrap;
  }
  /* light theme: darker text, so yellow and green keys stay readable */
  :global([data-theme='light']) .key {
    color: color-mix(in oklab, var(--k) 62%, black);
    background: color-mix(in oklab, var(--k) 22%, transparent);
  }
  .md {
    font-size: 0.8rem;
    line-height: 1.55;
  }
  .sm {
    font-size: 0.72rem;
    line-height: 1.45;
  }
</style>
