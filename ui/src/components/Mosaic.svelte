<script lang="ts">
  // A 2×2 cover mosaic from the artwork of up to four tracks (playlists without an
  // image, U6). One cover fills the square; two or three repeat to fill it.
  import Artwork from './Artwork.svelte'

  let { ids, size = 64, radius = '6px' }: { ids: number[]; size?: number | 'fill'; radius?: string } = $props()
  const tiles = $derived(ids.length >= 4 ? ids.slice(0, 4) : ids.length ? [0, 1, 2, 3].map((i) => ids[i % ids.length]) : [])
</script>

{#if ids.length === 1}
  <Artwork trackId={ids[0]} {size} {radius} />
{:else}
  <div class="mosaic" style:width={size === 'fill' ? '100%' : `${size}px`} style:height={size === 'fill' ? undefined : `${size}px`} style:border-radius={radius}>
    {#each tiles as id, i (i)}
      <Artwork trackId={id} size={size === 'fill' ? 'fill' : size / 2} radius="0" />
    {/each}
  </div>
{/if}

<style>
  .mosaic {
    display: grid;
    grid-template-columns: 1fr 1fr;
    overflow: hidden;
    flex-shrink: 0;
  }
</style>
