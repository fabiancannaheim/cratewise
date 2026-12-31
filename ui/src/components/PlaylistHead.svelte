<script lang="ts">
  // Top of a playlist, the same for your own and imported ones: cover, name, facts, actions.
  import type { Snippet } from 'svelte'
  import { Heart, ListMusic } from '@lucide/svelte'
  import type { Playlist } from '../lib/api'
  import Mosaic from './Mosaic.svelte'

  let { detail, covers, facts, actions }: { detail: Playlist; covers: number[]; facts: Snippet; actions: Snippet } = $props()
</script>

<header>
  {#if detail.image_url}<img src={detail.image_url} alt="" />
  {:else if covers.length}<div class="cover"><Mosaic ids={covers} size={176} radius="var(--radius-lg)" /></div>
  {:else}<div class="cover blank">{#if detail.source === 'spotify_liked'}<Heart size={52} strokeWidth={1.5} />{:else}<ListMusic size={52} strokeWidth={1.5} />{/if}</div>{/if}
  <div class="text">
    <h1 title={detail.name}>{detail.name}</h1>
    <div class="facts">{@render facts()}</div>
    <div class="actions">{@render actions()}</div>
  </div>
</header>

<style>
  header {
    display: flex;
    align-items: flex-end;
    gap: var(--s-7);
    margin-bottom: var(--s-7);
  }
  img,
  .cover {
    flex: none;
    width: 176px;
    height: 176px;
    border-radius: var(--radius-lg);
    object-fit: cover;
    box-shadow: var(--shadow);
  }
  .blank {
    display: grid;
    place-items: center;
    color: var(--faint);
    background: var(--surface-2);
    box-shadow: none;
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  h1 {
    display: -webkit-box;
    margin: 0;
    overflow: hidden;
    font-size: var(--t-6);
    line-height: 1.15;
    overflow-wrap: anywhere;
    line-clamp: 2;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
  }
  .facts {
    margin-top: var(--s-3);
    color: var(--muted);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
    margin-top: var(--s-6);
  }
</style>
