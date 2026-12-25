<script lang="ts">
  import { onMount } from 'svelte'
  import { api, type Root } from './lib/api'
  import { connectJobs, whenJobFinishes } from './lib/jobs.svelte'
  import { loadPrefs } from './lib/prefs.svelte'
  import { route } from './lib/router.svelte'
  import Sidebar from './components/Sidebar.svelte'
  import Player from './components/Player.svelte'
  import Toaster from './components/Toaster.svelte'
  import Welcome from './pages/Welcome.svelte'
  import Library from './pages/Library.svelte'
  import Overview from './pages/Overview.svelte'
  import Jobs from './pages/Jobs.svelte'
  import Settings from './pages/Settings.svelte'
  import Duplicates from './pages/Duplicates.svelte'
  import Issues from './pages/Issues.svelte'
  import History from './pages/History.svelte'
  import Playlists from './pages/Playlists.svelte'
  import Review from './pages/Review.svelte'
  import Genres from './pages/Genres.svelte'
  import QuarantineDialog from './components/QuarantineDialog.svelte'
  import CommandPalette from './components/CommandPalette.svelte'
  import ShortcutHelp from './components/ShortcutHelp.svelte'
  import { quarantine } from './lib/quarantine.svelte'
  import { typing, ui } from './lib/ui.svelte'

  let roots = $state<Root[] | null>(null)
  let serverDown = $state(false)

  async function loadRoots() {
    try {
      roots = await api.get<Root[]>('/api/roots')
      serverDown = false
    } catch {
      serverDown = true
    }
  }

  const theme = localStorage.getItem('cratewise.theme')
  if (theme) document.documentElement.dataset.theme = theme

  // Ctrl+K (⌘K) everywhere, even in a text field; "?" outside text fields.
  function keydown(e: KeyboardEvent) {
    if (quarantine.stage !== 'closed') return
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'k') {
      e.preventDefault()
      ui.shortcuts = false
      ui.palette = !ui.palette
    } else if (e.key === '?' && !typing(e) && !ui.palette && !ui.shortcuts && !e.ctrlKey && !e.metaKey) {
      e.preventDefault()
      ui.shortcuts = true
    }
  }

  onMount(() => {
    loadRoots()
    loadPrefs()
    connectJobs()
    return whenJobFinishes(loadRoots)
  })
</script>

<svelte:window onkeydown={keydown} />

<a class="skip" href="#main" onclick={(e) => (e.preventDefault(), document.getElementById('main')?.focus())}>Skip to content</a>
<div class="shell" style:--side={ui.collapsed ? 'var(--sidebar-collapsed)' : 'var(--sidebar)'}>
  <Sidebar />
  <main id="main" tabindex="-1">
    {#key route.page}
    <div class="fade">
    {#if serverDown}
      <div class="page">
        <h1>Can't reach Cratewise</h1>
        <p>The Cratewise program doesn't answer. Is it still running?</p>
        <button onclick={loadRoots}>Try again</button>
      </div>
    {:else if roots === null}
      <div class="page"></div>
    {:else if roots.length === 0 && route.page !== 'settings' && route.page !== 'playlists'}
      <Welcome onadded={loadRoots} />
    {:else if route.page === 'library'}
      <Library />
    {:else if route.page === 'overview'}
      <Overview />
    {:else if route.page === 'jobs'}
      <Jobs />
    {:else if route.page === 'settings'}
      <Settings onrootschanged={loadRoots} />
    {:else if route.page === 'duplicates'}
      <Duplicates />
    {:else if route.page === 'issues'}
      <Issues />
    {:else if route.page === 'genres'}
      <Genres />
    {:else if route.page === 'review'}
      <Review />
    {:else if route.page === 'history'}
      <History />
    {:else if route.page === 'playlists'}
      <Playlists />
    {:else}
      <div class="page">
        <h1>Page not found</h1>
        <a href="#/library">Go to the library</a>
      </div>
    {/if}
    </div>
    {/key}
  </main>
  <Player />
</div>
<QuarantineDialog />
<CommandPalette />
<ShortcutHelp />
<Toaster />

<style>
  .shell {
    display: grid;
    grid-template-columns: var(--side) 1fr;
    grid-template-rows: 1fr auto;
    height: 100vh;
    min-width: 1024px;
  }
  main {
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    /* a faint teal glow in the corner: depth without noise */
    background: radial-gradient(900px 500px at 0% 0%, var(--accent-soft), transparent 60%) no-repeat;
    background-size: 100% 100%;
  }
  main:focus {
    outline: none;
  }
  .fade {
    height: 100%;
    animation: cw-fade-in 160ms var(--ease);
  }
  .skip {
    position: fixed;
    left: 0.75rem;
    top: -3rem;
    z-index: 80;
    padding: 0.45rem 0.8rem;
    border-radius: var(--radius);
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 600;
  }
  .skip:focus {
    top: 0.75rem;
  }
  :global([data-theme='light']) main {
    background: none;
  }
</style>
