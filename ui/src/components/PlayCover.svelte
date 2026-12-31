<script lang="ts">
  // A cover that plays: the button shows on hover, on focus and while it sounds. Give it a
  // track, or draw something else inside (a mosaic).
  import type { Snippet } from 'svelte'
  import Artwork from './Artwork.svelte'
  import PlayIcon from './PlayIcon.svelte'

  let {
    name,
    on = false,
    onclick,
    trackId = null,
    seed = '',
    size = 40,
    always = false,
    children,
  }: {
    /** What sounds: "Listen to <name>". */
    name: string
    on?: boolean
    onclick: () => void
    trackId?: number | null
    seed?: string | null
    size?: number | 'fill'
    /** The button shows all the time: where listening is the point of the page. */
    always?: boolean
    children?: Snippet
  } = $props()

  const big = $derived(size === 'fill' || size > 100)
</script>

<button class={{ on, big, always, fill: size === 'fill' }} aria-label="{on ? 'Pause' : 'Listen to'} {name}" {onclick}>
  {#if children}{@render children()}{:else}<Artwork {trackId} {size} {seed} radius={big ? 'var(--radius-lg)' : 'var(--radius-sm)'} />{/if}
  <span class="disc"><PlayIcon playing={on} size={big ? 20 : 14} /></span>
</button>

<style>
  button {
    position: relative;
    flex: none;
    min-height: 0;
    padding: 0;
    background: none;
    border-radius: var(--radius);
  }
  .fill {
    width: 100%;
  }
  .disc {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    margin: auto;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
    transition: opacity var(--fast) var(--ease);
  }
  .big .disc {
    inset: auto auto var(--s-4) var(--s-4);
    width: 44px;
    height: 44px;
  }
  button:hover .disc,
  button:focus-visible .disc,
  .always .disc,
  .on .disc {
    opacity: 0.92;
  }
</style>
