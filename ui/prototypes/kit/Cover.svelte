<script lang="ts">
  import { Disc3 } from '@lucide/svelte'
  import { coverOf, type Song } from './state.svelte'
  let { song, size = '100%', radius = 6 }: { song: Song; size?: string; radius?: number } = $props()
  const hue = $derived([...song.artist].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7))
</script>

<span class="cover" style:width={size} style:border-radius="{radius}px" style:--h={hue}>
  {#if coverOf(song)}<img src={coverOf(song)} alt="" draggable="false" loading="lazy" />{:else}<Disc3 size="38%" strokeWidth={1.25} />{/if}
</span>

<style>
  .cover { display: grid; place-items: center; flex: none; aspect-ratio: 1; overflow: hidden; box-shadow: inset 0 0 0 1px var(--edge); color: oklch(var(--cover-ink) var(--cover-c) var(--h)); background: linear-gradient(135deg, oklch(var(--cover-l-1) var(--cover-c) var(--h)), oklch(var(--cover-l-2) var(--cover-c) var(--h))); }
  img { width: 100%; height: 100%; object-fit: cover; display: block; }
</style>
