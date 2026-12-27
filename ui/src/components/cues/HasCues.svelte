<script lang="ts">
  // A small mark behind a title: this song has cues.
  import { MapPin } from '@lucide/svelte'
  import { counts } from '../../lib/cues.svelte'

  let { id }: { id: number | undefined } = $props()
  const n = $derived(id === undefined ? 0 : (counts.of[id] ?? 0))
</script>

{#if n}<span title="{n} cue{n === 1 ? '' : 's'}"><MapPin size={14} aria-hidden="true" /><span class="sr-only">{n} cue{n === 1 ? '' : 's'}</span></span>{/if}

<style>
  span {
    color: var(--muted);
    vertical-align: -2px;
  }
</style>
