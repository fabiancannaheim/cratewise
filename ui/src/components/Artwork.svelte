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
    size?: number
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
  const px = $derived(Math.round(size * Math.min(2, window.devicePixelRatio || 1)))

  function hash(s: string): number {
    let h = 2166136261
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619)
    return h >>> 0
  }
  const hue = $derived(hash((seed || String(trackId ?? '')).toLowerCase()) % 360)
</script>

<div
  class="art"
  style:width="{size}px"
  style:height="{size}px"
  style:border-radius={radius}
  style:--h={hue}
>
  {#if !loaded}
    <div class="placeholder">
      <Disc3 size={Math.max(12, Math.round(size * 0.42))} strokeWidth={1.5} />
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
    overflow: hidden;
    background: var(--surface-3);
    box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.04);
  }
  .placeholder {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    color: oklch(0.85 0.05 var(--h) / 0.55);
    background:
      radial-gradient(circle at 30% 25%, oklch(0.42 0.09 var(--h) / 0.9), transparent 70%),
      linear-gradient(135deg, oklch(0.3 0.06 var(--h)), oklch(0.2 0.04 calc(var(--h) + 40)));
  }
  :global([data-theme='light']) .placeholder {
    color: oklch(0.45 0.06 var(--h) / 0.6);
    background:
      radial-gradient(circle at 30% 25%, oklch(0.9 0.06 var(--h)), transparent 70%),
      linear-gradient(135deg, oklch(0.84 0.05 var(--h)), oklch(0.78 0.04 calc(var(--h) + 40)));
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
