<script lang="ts">
  // Cover art of a track, lazy-loaded from the server's thumbnail cache. Without
  // artwork: a soft gradient made from the artist's name (the same artist always gets
  // the same colours) with a record icon.
  import { Disc3 } from '@lucide/svelte'

  let {
    trackId,
    size = 40,
    seed = '',
    radius = 'var(--radius)',
    onload,
  }: {
    trackId: number | null | undefined
    /** In px, or 'fill': as wide as its place. */
    size?: number | 'fill'
    seed?: string | null
    radius?: string
    onload?: (img: HTMLImageElement) => void
  } = $props()

  let failed = $state(false)
  let loaded = $state(false)
  let lastId: number | null | undefined
  $effect.pre(() => {
    if (trackId !== lastId) {
      lastId = trackId
      failed = false
      loaded = false
    }
  })

  // 2x for sharp pictures on high-DPI screens; the server rounds to its stored sizes.
  const px = $derived(size === 'fill' ? 512 : Math.round(size * Math.min(2, window.devicePixelRatio || 1)))

  function hash(s: string): number {
    let h = 2166136261
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619)
    return h >>> 0
  }
  const hue = $derived(hash((seed || String(trackId ?? '')).toLowerCase()) % 360)
</script>

<div
  class="art"
  style:width={size === 'fill' ? '100%' : `${size}px`}
  style:border-radius={radius}
  style:--h={hue}
>
  {#if !loaded}
    <div class="placeholder">
      <Disc3 size={size === 'fill' ? '34%' : Math.max(12, Math.round(size * 0.42))} strokeWidth={size === 'fill' ? 1 : 1.5} />
    </div>
  {/if}
  {#if trackId != null && !failed}
    <img
      src="/api/tracks/{trackId}/artwork?size={px}"
      alt=""
      loading="lazy"
      decoding="async"
      class={{ show: loaded }}
      onload={(e) => {
        loaded = true
        onload?.(e.currentTarget as HTMLImageElement)
      }}
      onerror={() => (failed = true)}
    />
  {/if}
</div>

<style>
  .art {
    position: relative;
    flex: none;
    aspect-ratio: 1;
    overflow: hidden;
    background: var(--surface-3);
    box-shadow: inset 0 0 0 1px var(--edge);
  }
  .placeholder {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    color: oklch(var(--cover-ink) var(--cover-c) var(--h));
    background: linear-gradient(
      135deg,
      oklch(var(--cover-l-1) var(--cover-c) var(--h)),
      oklch(var(--cover-l-2) var(--cover-c) var(--h))
    );
  }
  img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    opacity: 0;
    transition: opacity var(--slow) var(--ease);
  }
  img.show {
    opacity: 1;
  }
</style>
