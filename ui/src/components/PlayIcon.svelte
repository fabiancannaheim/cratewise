<script lang="ts">
  import { Pause, Play } from '@lucide/svelte'

  let { playing = false, size = 14 }: { playing?: boolean; size?: number } = $props()
</script>

{#if playing}<Pause {size} fill="currentColor" strokeWidth={0} />{:else}<Play
    {size}
    fill="currentColor"
    strokeWidth={0}
  />{/if}
