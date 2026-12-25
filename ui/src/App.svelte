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
  import QuarantineDialog from './components/QuarantineDialog.svelte'

  let roots = $state<Root[] | null>(null)
  let collapsed = $state(localStorage.getItem('cratewise.sidebar') === 'collapsed')
  $effect(() => localStorage.setItem('cratewise.sidebar', collapsed ? 'collapsed' : 'open'))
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

  onMount(() => {
    loadRoots()
    loadPrefs()
    connectJobs()
    return whenJobFinishes(loadRoots)
  })
</script>

<div class="shell" style:--side={collapsed ? 'var(--sidebar-collapsed)' : 'var(--sidebar)'}>
  <Sidebar bind:collapsed />
  <main>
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
  </main>
  <Player />
</div>
<QuarantineDialog />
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
  :global([data-theme='light']) main {
    background: none;
  }
</style>
