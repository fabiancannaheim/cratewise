<script lang="ts">
  // Beside a song in a playlist: the club check found something. `long`: says what, and plays it.
  import { OctagonAlert, TriangleAlert } from '@lucide/svelte'
  import type { ClubFound } from '../lib/api'
  import { clock, listenAt } from '../lib/clubmarks.svelte'

  let { found, long = false }: { found: ClubFound | undefined; long?: boolean } = $props()
  const why = $derived((found?.instead_of ? 'The copy for the stick: ' : '') + (found?.reasons.map((r) => r.text).join(' ') ?? ''))
  const at = $derived(found?.reasons.find((r) => r.at != null)?.at ?? null)
</script>

{#if found}
  {#if long}
    {#if at !== null}<button class="link" onclick={() => listenAt(found, at)}>Listen at {clock(at)}</button>{/if}
    <span class={found.level === 'problem' ? 'tone-bad' : 'tone-warn'} title={why}>{why}</span>
  {:else}
    <span class={['mark', found.level === 'problem' ? 'tone-bad' : 'tone-warn']} title={why} role="img" aria-label="{found.level === 'problem' ? 'Problem' : 'To look at'}: {why}">
      {#if found.level === 'problem'}<OctagonAlert size={15} />{:else}<TriangleAlert size={15} />{/if}
    </span>
  {/if}
{/if}

<style>
  .mark {
    position: relative;
    z-index: 1; /* above the title's stretched link, so its reason shows on hover */
    display: inline-flex;
    vertical-align: text-bottom;
  }
  button {
    position: relative;
    z-index: 1;
  }
</style>
