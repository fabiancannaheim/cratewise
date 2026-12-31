<script lang="ts">
  // Previous, play / pause, next. `onplay`: what play does when another track is loaded.
  import { LoaderCircle, Pause, Play, SkipBack, SkipForward } from '@lucide/svelte'
  import { next, player, previous, toggle } from '../lib/player.svelte'

  let { big = false, current = true, onplay = toggle }: { big?: boolean; current?: boolean; onplay?: () => void } = $props()
  const playing = $derived(current && player.playing)
</script>

<div class={['transport', { big }]}>
  <button class="icon" title="Previous (back to start)" aria-label="Previous" disabled={!current} onclick={previous}><SkipBack size={16} fill="currentColor" /></button>
  <button class="primary play" title="Play / pause (Space)" aria-label={playing ? 'Pause' : 'Play'} onclick={onplay}>
    {#if current && player.loading && !player.error}<LoaderCircle size={big ? 24 : 18} class="spin" />
    {:else if playing}<Pause size={big ? 22 : 16} fill="currentColor" />
    {:else}<Play size={big ? 22 : 16} fill="currentColor" />{/if}
  </button>
  <button class="icon" title="Next in the list" aria-label="Next" disabled={!current || !player.hasNext} onclick={next}><SkipForward size={16} fill="currentColor" /></button>
</div>

<style>
  .transport {
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
  .play {
    width: 36px;
    height: 36px;
    padding: 0;
    border-radius: 50%;
  }
  .big .play {
    width: 52px;
    height: 52px;
  }
  .big {
    gap: var(--s-3);
  }
  .play :global(.spin) {
    animation: spin 0.9s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
