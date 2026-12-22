<script lang="ts">
  // Browsers can't hand a web page the full path of a folder, so the server lists folders.
  import { api, errorText, type FolderList } from '../lib/api'

  let { value = $bindable(''), onpick }: { value?: string; onpick?: (path: string) => void } = $props()

  let open = $state(false)
  let listing = $state<FolderList | null>(null)
  let error = $state<string | null>(null)

  async function load(path: string | null) {
    error = null
    try {
      listing = await api.get<FolderList>('/api/fs/folders', { path })
    } catch (e) {
      error = errorText(e)
    }
  }

  function browse() {
    open = true
    load(value.trim() || null)
  }

  function choose(path: string) {
    value = path
    open = false
    onpick?.(path)
  }
</script>

<div class="row">
  <input bind:value placeholder="e.g. D:\Music" spellcheck="false" />
  <button onclick={browse}>Browse…</button>
</div>

{#if open}
  <div class="picker card">
    <div class="head">
      {#if listing?.path}
        <button class="small" disabled={!listing.parent} onclick={() => load(listing?.parent ?? null)}>↑ Up</button>
        <button class="small" onclick={() => load(null)}>Drives</button>
        <span class="mono path" title={listing.path}>{listing.path}</span>
      {:else}
        <span class="muted">Pick a starting point</span>
      {/if}
    </div>
    {#if error}<p class="error">{error}</p>{/if}
    <ul>
      {#each listing?.folders ?? [] as f (f.path)}
        <li><button class="link" onclick={() => load(f.path)}>📁 {f.name}</button></li>
      {:else}
        <li class="muted">No subfolders</li>
      {/each}
    </ul>
    <div class="foot">
      <button onclick={() => (open = false)}>Cancel</button>
      <button class="primary" disabled={!listing?.path} onclick={() => listing?.path && choose(listing.path)}>
        Use this folder
      </button>
    </div>
  </div>
{/if}

<style>
  .row {
    display: flex;
    gap: 0.5rem;
  }
  .row input {
    flex: 1;
  }
  .picker {
    margin-top: 0.5rem;
    padding: 0.75rem;
  }
  .head {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    margin-bottom: 0.5rem;
  }
  .path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0.25rem;
    max-height: 280px;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--bg);
  }
  li {
    padding: 0.15rem 0.25rem;
  }
  li button {
    color: var(--text);
    text-align: left;
  }
  .foot {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
    margin-top: 0.6rem;
  }
</style>
