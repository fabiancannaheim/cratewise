<script lang="ts">
  // The desktop app shows the system's folder dialog. Browsers can't hand a web page the
  // full path of a folder, so there the server lists folders.
  import { ArrowUp, Folder } from '@lucide/svelte'
  import { api, errorText, type FolderList } from '../lib/api'

  import { inDesktopApp, pickFolder } from '../lib/desktop'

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

  async function browse() {
    if (inDesktopApp) {
      try {
        const picked = await pickFolder(value.trim() || null)
        if (picked) choose(picked)
        return
      } catch {
        // No system dialog (some Linux desktops): use our own.
      }
    }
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
  <input bind:value placeholder="D:\Music" aria-label="Folder" spellcheck="false" />
  <button onclick={browse}>Browse…</button>
</div>

{#if open}
  <div class="picker card">
    <div class="head">
      {#if listing?.path}
        <button class="small" disabled={!listing.parent} onclick={() => load(listing?.parent ?? null)}><ArrowUp size={13} /> Up</button>
        <button class="small" onclick={() => load(null)}>Drives</button>
        <span class="mono path" title={listing.path}>{listing.path}</span>
      {:else}
        <span class="muted">Pick a starting point</span>
      {/if}
    </div>
    {#if error}<p class="error">{error}</p>{/if}
    <ul>
      {#each listing?.folders ?? [] as f (f.path)}
        <li><button class="ghost" onclick={() => load(f.path)}><Folder size={14} /> {f.name}</button></li>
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
    gap: var(--s-3);
  }
  .row input {
    flex: 1;
  }
  .picker {
    margin-top: var(--s-3);
    padding: var(--s-5);
  }
  .head {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    margin-bottom: var(--s-3);
  }
  .path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: var(--s-2);
    max-height: 280px;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--bg);
  }
  li {
    padding: var(--s-1) var(--s-2);
  }
  li button {
    color: var(--text);
    text-align: left;
  }
  .foot {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-3);
    margin-top: var(--s-4);
  }
</style>
