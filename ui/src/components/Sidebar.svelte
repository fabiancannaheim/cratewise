<script lang="ts">
  import { route } from '../lib/router.svelte'

  const items: { page: string; label: string; indent?: boolean; group?: boolean }[] = [
    { page: 'library', label: 'Library' },
    { page: 'overview', label: 'Overview' },
    { page: 'duplicates', label: 'Cleanup', group: true },
    { page: 'duplicates', label: 'Duplicates', indent: true },
    { page: 'issues', label: 'Issues', indent: true },
    { page: 'history', label: 'History' },
    { page: 'playlists', label: 'Playlists' },
    { page: 'jobs', label: 'Jobs' },
    { page: 'settings', label: 'Settings' },
  ]

  function toggleTheme() {
    const root = document.documentElement
    const next = root.dataset.theme === 'light' ? 'dark' : 'light'
    root.dataset.theme = next
    localStorage.setItem('cratewise.theme', next)
  }
</script>

<nav>
  <a class="brand" href="#/library">Cratewise</a>
  {#each items as item (item.label)}
    {#if item.group}
      <div class="group">{item.label}</div>
    {:else}
      <a class={{ active: route.page === item.page, indent: item.indent }} href="#/{item.page}">{item.label}</a>
    {/if}
  {/each}
  <div class="spacer"></div>
  <button class="link theme" onclick={toggleTheme}>Light / dark</button>
</nav>

<style>
  nav {
    grid-row: 1;
    display: flex;
    flex-direction: column;
    background: var(--surface);
    border-right: 1px solid var(--border);
    padding: 0.75rem 0.5rem;
    gap: 0.1rem;
  }
  .brand {
    font-weight: 700;
    font-size: 1.15rem;
    color: var(--accent);
    padding: 0.3rem 0.6rem 0.9rem;
  }
  a {
    color: var(--text);
    padding: 0.4rem 0.6rem;
    border-radius: var(--radius);
  }
  a:hover {
    background: var(--surface-2);
    text-decoration: none;
  }
  a.active {
    background: var(--surface-2);
    color: var(--accent);
    font-weight: 600;
  }
  .indent {
    padding-left: 1.4rem;
  }
  .group {
    color: var(--muted);
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 0.7rem 0.6rem 0.2rem;
  }
  .spacer {
    flex: 1;
  }
  .theme {
    font-size: 0.85rem;
    color: var(--muted);
    padding: 0.4rem 0.6rem;
    text-align: left;
  }
</style>
