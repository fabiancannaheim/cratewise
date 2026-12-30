<script lang="ts">
  import { onMount } from 'svelte'
  import { api, ApiError, type Root } from './lib/api'
  import { connectJobs, whenJobFinishes } from './lib/jobs.svelte'
  import { loadCounts } from './lib/cues.svelte'
  import { loadPrefs } from './lib/prefs.svelte'
  import { route } from './lib/router.svelte'
  import Sidebar from './components/Sidebar.svelte'
  import Splitter from './components/Splitter.svelte'
  import { paneWidth } from './lib/panes.svelte'
  import Player from './components/Player.svelte'
  import Toaster from './components/Toaster.svelte'
  import Trust from './pages/Trust.svelte'
  import Judge from './pages/Judge.svelte'
  import Info from './pages/Info.svelte'
  import Setup from './pages/Setup.svelte'
  import Library from './pages/Library.svelte'
  import Overview from './pages/Overview.svelte'
  import Jobs from './pages/Jobs.svelte'
  import Loading from './components/Loading.svelte'
  import Settings from './pages/Settings.svelte'
  import Duplicates from './pages/Duplicates.svelte'
  import Issues from './pages/Issues.svelte'
  import History from './pages/History.svelte'
  import Playlists from './pages/Playlists.svelte'
  import Bags from './pages/Bags.svelte'
  import Album from './pages/Album.svelte'
  import Anatomy from './pages/Anatomy.svelte'
  import Ear from './pages/Ear.svelte'
  import Yardstick from './pages/Yardstick.svelte'
  import Flight from './pages/Flight.svelte'
  import Sound from './pages/Sound.svelte'
  import Cues from './pages/Cues.svelte'
  import Review from './pages/Review.svelte'
  import Games from './pages/Games.svelte'
  import Views from './pages/Views.svelte'
  import Genres from './pages/Genres.svelte'
  import UpdateDialog from './components/UpdateDialog.svelte'
  import Tidy from './pages/Tidy.svelte'
  import Upgrades from './pages/Upgrades.svelte'
  import Usb from './pages/Usb.svelte'
  import Friends from './pages/Friends.svelte'
  import Friend from './pages/Friend.svelte'
  import Share from './pages/Share.svelte'
  import BuildSet from './pages/BuildSet.svelte'
  import Samples from './pages/Samples.svelte'
  import Studio from './pages/Studio.svelte'
  import Shopping from './pages/Shopping.svelte'
  import Backups from './components/Backups.svelte'
  import AskDialog from './components/AskDialog.svelte'
  import QuarantineDialog from './components/QuarantineDialog.svelte'
  import CommandPalette from './components/CommandPalette.svelte'
  import ShortcutHelp from './components/ShortcutHelp.svelte'
  import { quarantine } from './lib/quarantine.svelte'
  import { watchForUpdates } from './lib/updates.svelte'
  import { typing, ui } from './lib/ui.svelte'

  let roots = $state<Root[] | null>(null)
  let serverDown = $state(false)
  let damaged = $state(false) // the database can't be opened (D-149)

  async function loadRoots() {
    try {
      roots = await api.get<Root[]>('/api/roots')
      serverDown = damaged = false
    } catch (e) {
      damaged = e instanceof ApiError && e.status === 503
      serverDown = !damaged
    }
  }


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
    void loadCounts()
    connectJobs()
    const stops = [whenJobFinishes(loadRoots), watchForUpdates()]
    return () => stops.forEach((stop) => stop())
  })
</script>

<svelte:window onkeydown={keydown} />

<a class="skip" href="#main" onclick={(e) => (e.preventDefault(), document.getElementById('main')?.focus())}>Skip to content</a>
<div class="shell" style:--menu={paneWidth('menu', 'var(--rail)', 170, 800)}>
  <Sidebar />
  <Splitter name="menu" label="Width of the menu" sizes="before" min={170} rest={800} alone />
  <main id="main" tabindex="-1">
    {#key route.page}
    <div class="fade">
    {#if damaged}
      <div class="page rescue"><Backups closed /></div>
    {:else if serverDown}
      <div class="page">
        <h1>Can't reach Cratewise</h1>
        <p>The Cratewise program doesn't answer. Is it still running?</p>
        <button onclick={loadRoots}>Try again</button>
      </div>
    {:else if roots === null}
      <div class="page"><Loading rows={8} /></div>
    {:else if roots.length === 0 && !['settings', 'playlists', 'friends', 'friend', 'shopping', 'studio', 'samples'].includes(route.page)}
      <Setup first onadded={loadRoots} />
    {:else if route.page === 'setup'}
      <Setup onadded={loadRoots} />
    {:else if route.page === 'info'}
      <Info />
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
    {:else if route.page === 'upgrades'}
      <Upgrades />
    {:else if route.page === 'issues'}
      <Issues />
    {:else if route.page === 'genres'}
      <Genres />
    {:else if route.page === 'review'}
      <Review />
    {:else if route.page === 'history'}
      <History />
    {:else if route.page === 'cues'}
      <Cues />
    {:else if route.page === 'trust'}
      <Trust />
    {:else if route.page === 'judge'}
      <Judge />
    {:else if route.page === 'bags'}
      <Bags />
    {:else if route.page === 'games'}
      <Games />
    {:else if route.page === 'views'}
      <Views />
    {:else if route.page === 'yardstick'}
      <Yardstick />
    {:else if route.page === 'ear'}
      {#key route.params.get('for')}<Ear scale={route.params.get('for') ?? ''} />{/key}
    {:else if route.page === 'anatomy'}
      <Anatomy />
    {:else if route.page === 'flight'}
      <Flight />
    {:else if route.page === 'sound'}
      <Sound />
    {:else if route.page === 'album'}
      <Album />
    {:else if route.page === 'playlists'}
      <Playlists />
    {:else if route.page === 'tidy'}
      <Tidy />
    {:else if route.page === 'usb'}
      <Usb />
    {:else if route.page === 'friends'}
      <Friends />
    {:else if route.page === 'friend'}
      <Friend />
    {:else if route.page === 'set'}
      <BuildSet />
    {:else if route.page === 'shopping'}
      <Shopping />
    {:else if route.page === 'samples'}
      <Samples />
    {:else if route.page === 'studio'}
      <Studio />
    {:else if route.page === 'share'}
      <Share />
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
<AskDialog />
<UpdateDialog />
<CommandPalette />
<ShortcutHelp />
<Toaster />

<style>
  .shell {
    display: grid;
    grid-template-columns: var(--menu) 0 1fr;
    grid-template-rows: 1fr auto;
    height: 100vh;
    min-width: 1024px;
  }
  .rescue {
    max-width: 760px;
  }
  .shell > :global(.splitter) {
    grid-area: 1 / 2 / 3 / 3;
    background: transparent;
  }
  main {
    grid-column: 3;
    min-width: 0;
    min-height: 0;
    position: relative; /* hidden labels inside belong to this frame, not to the page */
    overflow: clip; /* not 'hidden': jumping to a section must not scroll the frame */
  }
  main:focus {
    outline: none;
  }
  .fade {
    height: 100%;
    animation: cw-fade-in var(--fast) var(--ease);
  }
  .skip {
    position: fixed;
    left: 0.75rem;
    top: -3rem;
    z-index: 80;
    padding: var(--s-3) var(--s-5);
    border-radius: var(--radius);
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 600;
  }
  .skip:focus {
    top: 0.75rem;
  }
</style>
