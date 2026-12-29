<script lang="ts">
  // Said wherever files would be moved, while they are protected.
  import { ShieldCheck } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { loadProtection, protection } from '../lib/protection.svelte'
  import { href } from '../lib/router.svelte'

  let { onleave }: { /** The link was followed: a dialog closes itself. */ onleave?: () => void } = $props()
  onMount(() => void loadProtection())
</script>

{#if protection.on}
  <p role="status"><ShieldCheck size={18} /><span>Your files are protected: nothing is moved. You can look at everything. <a href={href('settings', { to: 'protect' })} onclick={onleave}>Change this in Settings</a></span></p>
{/if}

<style>
  p {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin: 0;
    padding: var(--s-3) var(--s-4);
    border-radius: var(--radius);
    background: var(--surface-2);
  }
</style>
