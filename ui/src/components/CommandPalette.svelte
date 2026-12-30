<script lang="ts">
  // Ctrl+K: jump to a page, find a track, or run an action (U7).
  import { AArrowUp, Activity, ArrowUpCircle, AudioLines, AudioWaveform, ChartNetwork, Copy, Ear, FolderSearch, FolderTree, History, Keyboard, LayoutDashboard, Library, ListChecks, ListMusic, Moon, Mountain, Network, Orbit, Package, Play, ScanSearch, Search, Settings, Share2, ShoppingBag, Sun, Tags, TriangleAlert, Usb, Users } from '@lucide/svelte'
  import type { Component } from 'svelte'
  import { tick } from 'svelte'
  import { api, errorText, type Track, type TrackPage } from '../lib/api'
  import * as f from '../lib/format'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import { play, player, toggle } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { askNewPlaylist } from '../lib/playlists'
  import { exportToUsb } from '../lib/usb.svelte'
  import { DENSITIES, setDensity, toggleTheme, ui } from '../lib/ui.svelte'

  type Cmd = {
    id: string
    label: string
    group: 'Go to' | 'Problems' | 'Actions' | 'Songs'
    icon: Component<{ size?: number }>
    words?: string
    hint?: string
    run: () => void
  }

  let query = $state('')
  let active = $state(0)
  let tracks = $state<Track[]>([])
  let input: HTMLInputElement | undefined = $state()
  let listEl: HTMLElement | undefined = $state()
  let returnFocus: HTMLElement | null = null

  const go = (page: string, params: Record<string, string> = {}) => () => navigate(page, params)

  async function startJob(kind: string, label: string) {
    try {
      await api.post('/api/jobs', { kind })
      toast(`${label} started.`, { tone: 'info', action: { label: 'Show', run: () => navigate('jobs') } })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  const commands = $derived<Cmd[]>([
    { id: 'p-library', group: 'Go to', label: 'Library', icon: Library, words: 'tracks songs files', run: go('library') },
    { id: 'p-overview', group: 'Go to', label: 'Overview', icon: LayoutDashboard, words: 'dashboard health charts stats', run: go('overview') },
    { id: 'p-playlists', group: 'Go to', label: 'Playlists', icon: ListMusic, words: 'spotify csv own', run: go('playlists') },
    { id: 'a-set', group: 'Actions', label: 'Build a set', icon: ListMusic, words: 'dj gig mix order suggest playlist', run: go('set') },
    { id: 'a-newlist', group: 'Actions', label: 'New playlist', icon: ListMusic, words: 'create make own', run: askNewPlaylist },
    { id: 'p-friends', group: 'Go to', label: 'Friends', icon: Users, words: 'libraries compare', run: go('friends') },
    { id: 'p-share', group: 'Go to', label: 'Share my library', icon: Share2, words: 'friends export send file', run: go('share') },
    { id: 'p-samples', group: 'Go to', label: 'Samples', icon: Orbit, words: 'sounds splice ableton kick snare hat loop one shot producer galaxy map', run: go('samples') },
    { id: 'p-studio', group: 'Go to', label: 'Studio: my track against references', icon: AudioWaveform, words: 'compare producer mix master bounce loudness eq reference', run: go('studio') },
    { id: 'p-shopping', group: 'Go to', label: 'Shopping list', icon: ShoppingBag, words: 'buy get songs beatport bandcamp friends', run: go('shopping') },
    { id: 'p-share', group: 'Go to', label: 'Share your landscape', icon: Share2, words: 'picture image export friends post interactive page 3d', run: go('overview', { share: '1' }) },
    { id: 'p-yardstick', group: 'Go to', label: 'Test (yardstick): say the genre by ear', icon: Ear, words: 'measure genre label test accuracy benchmark', run: go('yardstick') },
    { id: 'p-ear', group: 'Go to', label: 'Teach: compare two songs', icon: Ear, words: 'train learn teach label guess peak warm-up machine learning experiment', run: go('ear') },
    { id: 'p-anatomy', group: 'Go to', label: 'Anatomy of your library', icon: ChartNetwork, words: 'attributes ring fingerprint profile correlation together picture', run: go('anatomy') },
    { id: 'p-judge', group: 'Go to', label: 'Your ear: everything that needs your answer', icon: Ear, words: 'review games teach test judge decide questions', run: go('judge') },
    { id: 'p-trust', group: 'Go to', label: 'How good are the attributes?', icon: Ear, words: 'trust quality dark groove accuracy model measured', run: go('trust') },
    { id: 'p-info', group: 'Go to', label: 'Song info: Discogs, MusicBrainz, sound models', icon: Tags, words: 'online internet lookup fill missing pull data genre label year enrich', run: go('info') },
    { id: 'p-setup', group: 'Go to', label: 'Setup guide', icon: ListChecks, words: 'wizard start first steps begin help', run: go('setup') },
    { id: 'p-bags', group: 'Go to', label: 'Pack your music into bags', icon: Package, words: 'genres tree start top level main vision organise', run: go('bags') },
    { id: 'p-games', group: 'Go to', label: 'Genre games: odd one out, where does it live', icon: Ear, words: 'play sort listen genre mess wrong', run: go('games') },
    { id: 'p-backups', group: 'Go to', label: 'Backups', icon: Settings, words: 'restore copy database damaged go back', run: go('settings', { to: 'backups' }) },
    { id: 'p-views', group: 'Go to', label: 'Did your view change?', icon: Ear, words: 'genre answers contradict changed mind opinion', run: go('views') },
    { id: 'p-genres', group: 'Go to', label: 'Genre map', icon: Network, words: 'genres styles sunburst', run: go('genres') },
    { id: 'p-genre-tree', group: 'Go to', label: 'Edit the genre tree', icon: Network, words: 'genres rename merge alias', run: go('genres', { tab: 'tree' }) },
    { id: 'p-genre-unmapped', group: 'Go to', label: 'Unmapped genre tags', icon: Network, words: 'genres map tags', run: go('genres', { tab: 'unmapped' }) },
    { id: 'p-duplicates', group: 'Go to', label: 'Duplicates', icon: Copy, words: 'copies double', run: go('duplicates') },
    { id: 'p-upgrades', group: 'Go to', label: 'Upgrades', icon: ArrowUpCircle, words: 'better copy quality lossless replace swap beatport', run: go('upgrades') },
    { id: 'p-issues', group: 'Go to', label: 'Issues', icon: TriangleAlert, words: 'problems', run: go('issues') },
    { id: 'p-review', group: 'Go to', label: 'Review suggestions', icon: ListChecks, words: 'tags details accept', run: go('review') },
    { id: 'p-history', group: 'Go to', label: 'History', icon: History, words: 'undo quarantine', run: go('history') },
    { id: 'p-jobs', group: 'Go to', label: 'Jobs', icon: Activity, words: 'progress running', run: go('jobs') },
    { id: 'p-settings', group: 'Go to', label: 'Settings', icon: Settings, words: 'folders preferences key notation', run: go('settings') },
    { id: 'i-fake', group: 'Problems', label: 'Fake lossless files', icon: TriangleAlert, words: 'issues flac wav', run: go('issues', { kind: 'fake_lossless' }) },
    { id: 'i-low', group: 'Problems', label: 'Low bitrate files', icon: TriangleAlert, words: 'issues quality shopping', run: go('issues', { kind: 'low_bitrate' }) },
    { id: 'i-tags', group: 'Problems', label: 'Files with missing tags', icon: TriangleAlert, words: 'issues artist title beatport', run: go('issues', { kind: 'missing_tags' }) },
    { id: 'i-clip', group: 'Problems', label: 'Heavy clipping', icon: TriangleAlert, words: 'issues loud', run: go('issues', { kind: 'clipping' }) },
    { id: 'i-cut', group: 'Problems', label: 'Cut-off files', icon: TriangleAlert, words: 'issues truncated broken download short', run: go('issues', { kind: 'truncated' }) },
    { id: 'i-quiet', group: 'Problems', label: 'Quiet songs', icon: TriangleAlert, words: 'issues loudness gain volume', run: go('issues', { kind: 'quiet' }) },
    { id: 'i-bpm', group: 'Problems', label: 'BPM differs from tag', icon: TriangleAlert, words: 'issues tempo', run: go('issues', { kind: 'bpm_mismatch' }) },
    { id: 'a-scan', group: 'Actions', label: 'Scan music folders', icon: FolderSearch, words: 'new files rescan', run: () => startJob('scan', 'Scan') },
    { id: 'a-analyze', group: 'Actions', label: 'Analyze new songs', icon: AudioLines, words: 'bpm key energy quality', run: () => startJob('analyze', 'Analysis') },
    { id: 'a-dupes', group: 'Actions', label: 'Search for duplicates again', icon: ScanSearch, words: 'find copies', run: () => startJob('find_duplicates', 'Duplicate search') },
    { id: 'a-identify', group: 'Actions', label: 'Identify new songs online', icon: ScanSearch, words: 'musicbrainz acoustid label year isrc cover', run: () => startJob('identify', 'Identifying') },
    { id: 'a-tidy', group: 'Actions', label: 'Tidy folders', icon: FolderTree, words: 'move gather year organize sort files', run: go('tidy') },
    { id: 'a-usb', group: 'Actions', label: 'Export playlists to USB stick', icon: Usb, words: 'stick cdj xdj pioneer rekordbox player', run: () => exportToUsb() },
    { id: 'p-online', group: 'Go to', label: 'Online services (keys, switches)', icon: Settings, words: 'acoustid musicbrainz cover art key', run: go('settings', { to: 'online' }) },
    { id: 'a-issues', group: 'Actions', label: 'Check for issues again', icon: ScanSearch, words: 'problems', run: () => startJob('find_issues', 'Issue check') },
    ...(player.track
      ? [{ id: 'a-play', group: 'Actions' as const, label: player.playing ? 'Pause' : 'Play', icon: Play, words: 'player music', hint: 'Space', run: toggle },
         { id: 'a-scene', group: 'Actions' as const, label: 'See the playing song as a landscape', icon: Mountain, words: 'sound 3d spectrum picture frequencies', run: go('sound', { id: String(player.track.id) }) }]
      : []),
    { id: 'a-theme', group: 'Actions', label: ui.light ? 'Dark theme' : 'Light theme', icon: ui.light ? Moon : Sun, words: 'colours mode', run: toggleTheme },
    ...DENSITIES.filter((d) => d !== ui.density).map((d) => ({ id: `a-${d}`, group: 'Actions' as const, label: `${d[0].toUpperCase()}${d.slice(1)} view`, icon: AArrowUp, words: 'text size density bigger smaller spacing rows', run: () => setDensity(d) })),
    { id: 'a-keys', group: 'Actions', label: 'Keyboard shortcuts', icon: Keyboard, words: 'help keys', hint: '?', run: () => (ui.shortcuts = true) },
    // Every own genre, found by name or other name (only while typing).
    ...(genreState.tree?.nodes ?? []).map((g) => ({
      id: `g-${g.id}`, group: 'Go to' as const, label: `Genre: ${g.name}`, icon: Network,
      words: `${g.aliases.join(' ')} genre`, hint: g.tracks.toLocaleString(), run: go('genres', { g: String(g.id) }),
    })),
  ]) // prettier-ignore

  $effect(() => {
    if (ui.palette) loadGenres()
  })

  /** Every word of the query must start a word in the label or keywords (or appear
   * inside the label); words at the start of the label count most. */
  function score(c: Cmd, q: string): number {
    const label = c.label.toLowerCase()
    const words = `${label} ${c.words ?? ''}`.split(/[\s–-]+/)
    let total = 0
    for (const w of q.split(/\s+/).filter(Boolean)) {
      if (label.startsWith(w)) total += 4
      else if (words.some((x) => x.startsWith(w))) total += 3
      else if (w.length >= 3 && label.includes(w)) total += 1
      else return 0
    }
    return total
  }

  const shown = $derived.by(() => {
    const q = query.trim().toLowerCase()
    const cmds = q
      ? commands
          .map((c) => ({ c, s: score(c, q) }))
          .filter((x) => x.s > 0)
          .sort((a, b) => b.s - a.s)
          .map((x) => x.c)
          .slice(0, 8)
      : commands.filter((c) => c.group !== 'Problems' && !c.id.startsWith('g-'))
    const found: Cmd[] = tracks.map((t) => ({
      id: `t-${t.id}`,
      group: 'Songs',
      label: `${t.artist ?? '?'} – ${t.title ?? t.filename}${t.mix ? ` (${t.mix})` : ''}`,
      icon: Search,
      hint: f.duration(t.duration_s),
      run: () => {
        location.hash = href('library', { track: t.id })
        play(t)
      },
    }))
    return q ? [...cmds.slice(0, 5), ...found, ...cmds.slice(5)] : cmds
  })

  $effect(() => {
    void shown.length
    active = Math.min(active, Math.max(0, shown.length - 1))
  })

  let timer: ReturnType<typeof setTimeout> | undefined
  let seq = 0
  function search() {
    active = 0
    clearTimeout(timer)
    const q = query.trim()
    const mine = ++seq
    if (q.length < 2) return void (tracks = [])
    timer = setTimeout(async () => {
      try {
        const page = await api.get<TrackPage>('/api/tracks', { q, limit: 6 })
        if (mine === seq) tracks = page.items
      } catch {
        if (mine === seq) tracks = []
      }
    }, 150)
  }

  $effect(() => {
    if (ui.palette) {
      returnFocus = document.activeElement as HTMLElement | null
      query = ''
      tracks = []
      active = 0
      tick().then(() => input?.focus())
    }
  })

  function close() {
    ui.palette = false
    returnFocus?.focus?.()
  }

  function run(c: Cmd | undefined) {
    if (!c) return
    ui.palette = false
    c.run()
  }

  async function keydown(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const n = shown.length
      if (!n) return
      active = (active + (e.key === 'ArrowDown' ? 1 : -1) + n) % n
      await tick()
      listEl?.querySelector(`#cmd-${active}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') {
      e.preventDefault()
      run(shown[active])
    } else if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'Tab') e.preventDefault() // focus stays in the box
  }
</script>

{#if ui.palette}
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div class="backdrop" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="palette" role="dialog" aria-modal="true" aria-label="Commands">
      <div class="search">
        <Search size={18} />
        <input
          bind:this={input}
          bind:value={query}
          oninput={search}
          onkeydown={keydown}
          placeholder="Go to a page, find a song, or run an action…"
          role="combobox"
          aria-expanded="true"
          aria-controls="cmd-list"
          aria-activedescendant={shown.length ? `cmd-${active}` : undefined}
          aria-autocomplete="list"
          spellcheck="false"
        />
        <kbd>Esc</kbd>
      </div>
      <div class="list" id="cmd-list" role="listbox" aria-label="Results" bind:this={listEl}>
        {#each shown as c, i (c.id)}
          {#if i === 0 || shown[i - 1].group !== c.group}
            <div class="group" role="presentation">{c.group}</div>
          {/if}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <div
            id="cmd-{i}"
            class={['item', { on: i === active }]}
            role="option"
            tabindex="-1"
            aria-selected={i === active}
            onclick={() => run(c)}
            onpointermove={() => (active = i)}
          >
            <c.icon size={16} />
            <span class="label">{c.label}</span>
            {#if c.hint}<span class="hint">{c.hint}</span>{/if}
          </div>
        {:else}
          <div class="empty muted">Nothing found for “{query}”.</div>
        {/each}
      </div>
      <div class="foot faint">
        <span><kbd>↑</kbd> <kbd>↓</kbd> choose</span>
        <span><kbd>Enter</kbd> open</span>
        <span>Songs open in the library and start playing</span>
      </div>
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: var(--scrim);
    display: flex;
    justify-content: center;
    align-items: flex-start;
    padding-top: 14vh;
    animation: fade var(--fast) var(--ease);
  }
  .palette {
    width: min(620px, 92vw);
    background: var(--surface-2);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
    overflow: hidden;
    animation: rise var(--slow) var(--ease);
  }
  .search {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-4) var(--s-5);
    border-bottom: 1px solid var(--border);
    color: var(--muted);
  }
  .search input {
    flex: 1;
    border: none;
    background: none;
    font-size: var(--t-3);
    padding: var(--s-1) 0;
    color: var(--text);
    box-shadow: none;
  }
  .search input:focus {
    outline: none;
  }
  .list {
    max-height: 52vh;
    overflow-y: auto;
    padding: var(--s-2);
  }
  .group {
    font-size: var(--t-2);


    color: var(--faint);
    padding: var(--s-4) var(--s-4) var(--s-2);
  }
  .item {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) var(--s-4);
    border-radius: var(--radius);
    color: var(--muted);
    cursor: pointer;
  }
  .item.on {
    background: var(--accent-soft);
    color: var(--text);
  }
  .item.on :global(svg) {
    color: var(--accent);
  }
  .label {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text);
  }
  .hint {
    font-size: var(--t-2);
    font-variant-numeric: tabular-nums;
    color: var(--faint);
  }
  .item.on .hint {
    color: var(--muted);
  }
  .foot kbd,
  .foot {
    color: var(--muted);
  }
  .empty {
    padding: var(--s-5) var(--s-4);
  }
  .foot {
    display: flex;
    gap: var(--s-6);
    padding: var(--s-3) var(--s-5);
    border-top: 1px solid var(--border);
    font-size: var(--t-2);
  }
  .foot span:last-child {
    margin-left: auto;
  }
  @keyframes fade {
    from {
      opacity: 0;
    }
  }
  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(-6px) scale(0.99);
    }
  }
</style>
