<script lang="ts">
  // Settings in plain language. Every change is saved right away; what only a few people
  // need (speed, server, files) is under "Advanced".
  import { ArrowDown, ArrowUp, FolderPlus, ScanSearch, X } from '@lucide/svelte'
  import { onMount, type Snippet } from 'svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import OnlineServices from '../components/OnlineServices.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import Select from '../components/Select.svelte'
  import AiFacts from '../components/AiFacts.svelte'
  import DiscogsData from '../components/DiscogsData.svelte'
  import LabelLists from '../components/LabelLists.svelte'
  import SoundModels from '../components/SoundModels.svelte'
  import SwitchFolder from '../components/SwitchFolder.svelte'
  import SpotifyConnect from '../components/SpotifyConnect.svelte'
  import ValueSources from '../components/ValueSources.svelte'
  import { inDesktopApp } from '../lib/desktop'
  import { lookForUpdate, updates } from '../lib/updates.svelte'
  import { api, errorText, type Root, type Settings } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { date } from '../lib/format'
  import { KEY_NOTATIONS, showKey } from '../lib/keys'
  import { href } from '../lib/router.svelte'
  import { prefs, setKeyNotation } from '../lib/prefs.svelte'
  import { toast } from '../lib/toast.svelte'
  import { DENSITIES, setDensity, toggleTheme, ui } from '../lib/ui.svelte'

  let { onrootschanged }: { onrootschanged: () => void } = $props()

  const FORMATS = ['aiff', 'flac', 'wav', 'mp3', 'm4a']

  let roots = $state<Root[]>([])
  let s = $state<Settings | null>(null)
  let failed = $state<string | null>(null)
  let newRoot = $state('')
  let switching = $state<Root | null>(null)
  let newPreferred = $state('')
  let advanced = $state(false)

  // The page is long: a list of its parts stays beside it.
  const PARTS = [
    { id: 'folders', label: 'Music folders' },
    { id: 'display', label: 'Display' },
    { id: 'copies', label: 'Which copy to keep' },
    { id: 'spotify', label: 'Spotify' },
    { id: 'sound', label: 'Sound models' },
    { id: 'labels', label: 'Moods and roles' },
    { id: 'discogs', label: 'Discogs' },
    { id: 'online', label: 'Online services' },
    { id: 'ai', label: 'AI fact search' },
    { id: 'edits', label: 'Edits and details' },
    ...(inDesktopApp ? [{ id: 'updates-part', label: 'Updates' }] : []),
    { id: 'advanced-part', label: 'Advanced' },
  ]
  let here = $state('folders')
  function jump(id: string) {
    if (id === 'advanced-part') advanced = true
    here = id
    goal = id
    document.getElementById(id)?.scrollIntoView({ block: 'start' })
  }
  // Parts above it may still be loading and push it away: it is held until the user moves on.
  let goal: string | null = null
  const leave = () => (goal = null)
  function hold(col: HTMLElement) {
    const grown = new ResizeObserver(() => goal && document.getElementById(goal)?.scrollIntoView({ block: 'start' }))
    grown.observe(col)
    return () => grown.disconnect()
  }
  /** The part at the top of the window is the marked one. */
  function scrolled(e: Event) {
    const page = e.currentTarget as HTMLElement
    if (page.scrollTop + page.clientHeight >= page.scrollHeight - 4) return // the last ones never reach the top
    const top = page.getBoundingClientRect().top + 120
    here = PARTS.filter((p) => (document.getElementById(p.id)?.getBoundingClientRect().top ?? Infinity) <= top).at(-1)?.id ?? 'folders'
  }

  // Editable copies of config values.
  let workers = $state(0)
  let seconds = $state(90)
  let quarantine = $state('')
  let port = $state(8765)
  let openBrowser = $state(true)
  let checkUpdates = $state(true)
  let formats = $state<string[]>([])
  let preferredFolders = $state<string[]>([])

  const say = (text: string, error = false) => toast(text, { tone: error ? 'error' : 'ok' })

  function fill(next: Settings) {
    s = next
    if (!next.config) return
    const c = next.config
    workers = c.analysis.workers
    seconds = c.analysis.analyze_seconds
    quarantine = c.library.quarantine_dir
    port = c.server.port
    openBrowser = c.server.open_browser
    checkUpdates = c.updates.check
    formats = [...c.cleanup.preferred_formats, ...FORMATS.filter((f) => !c.cleanup.preferred_formats.includes(f))]
    preferredFolders = [...c.cleanup.preferred_folders]
  }
  async function load() {
    try {
      const [r, next] = await Promise.all([api.get<Root[]>('/api/roots'), api.get<Settings>('/api/settings')])
      roots = r
      fill(next)
      failed = null
    } catch (e) {
      failed = errorText(e)
    }
  }
  onMount(load)

  async function addRoot() {
    try {
      const r = await api.post<Root>('/api/roots', { path: newRoot.trim() })
      newRoot = ''
      await load()
      onrootschanged()
      say(`Added ${r.path}. Start a scan to read it.`)
    } catch (e) {
      say(errorText(e), true)
    }
  }
  async function setEnabled(r: Root, enabled: boolean) {
    try {
      await api.patch(`/api/roots/${r.id}`, { enabled })
      await load()
    } catch (e) {
      say(errorText(e), true)
    }
  }
  async function removeRoot(r: Root) {
    const ok = await ask({
      title: 'Forget this folder?',
      text:
        `${r.path}: Cratewise forgets its ${r.track_count.toLocaleString()} tracks and their analysis. ` +
        'Nothing on disk is touched. You can add the folder again later, it is then analyzed anew.',
      action: 'Forget folder',
      danger: true,
    })
    if (!ok) return
    try {
      await api.del(`/api/roots/${r.id}`)
      await load()
      onrootschanged()
      say(`Forgot ${r.path}.`)
    } catch (e) {
      say(errorText(e), true)
    }
  }
  async function scan() {
    try {
      await api.post('/api/jobs', { kind: 'scan' })
      await api.post('/api/jobs', { kind: 'analyze' })
      say('Scan and analysis queued: progress is shown on the left.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function clubCheck() {
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { club: true } })
      say('Club check queued: tracks not checked yet are read once more.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function save() {
    try {
      const before = s?.config?.server.port
      fill(
        await api.put<Settings>('/api/settings', {
          analysis: { workers, analyze_seconds: Number(seconds) },
          library: { quarantine_dir: quarantine.trim() },
          server: { port: Number(port), open_browser: openBrowser },
          updates: { check: checkUpdates },
          cleanup: { preferred_formats: $state.snapshot(formats), preferred_folders: $state.snapshot(preferredFolders) },
        }),
      )
      say(before !== port ? 'Saved. The new port is used after restarting Cratewise.' : 'Saved.')
    } catch (e) {
      say(errorText(e), true)
      await load() // show what is really stored
    }
  }
  function moveFormat(i: number, by: number) {
    ;[formats[i], formats[i + by]] = [formats[i + by], formats[i]]
    void save()
  }
  const workerOptions = $derived(
    [...new Set([0, 1, 2, 4, 6, 8, workers])]
      .sort((a, b) => a - b)
      .map((n) => ({
        value: String(n),
        label: n === 0 ? `Automatic (${s?.auto_workers ?? 1} at once)` : n === 1 ? 'One track at a time' : `${n} tracks at once`,
      })),
  )
</script>

{#if switching}
  <SwitchFolder root={switching} onclose={() => (switching = null)} ondone={() => (load(), onrootschanged())} />
{/if}

{#snippet row(title: string, help: string | null, control: Snippet, id?: string)}
  <div class="row">
    <div class="about">
      {#if id}<label for={id}>{title}</label>{:else}<h3>{title}</h3>{/if}
      {#if help}<p>{help}</p>{/if}
    </div>
    <div class="control">{@render control()}</div>
  </div>
{/snippet}

{#snippet addFolder()}
  <div class="line"><FolderPicker bind:value={newRoot} /><button disabled={!newRoot.trim()} onclick={addRoot}><FolderPlus size={14} /> Add folder</button></div>
{/snippet}
{#snippet density()}
  <div class="seg" role="group" aria-label="Text and spacing">
    {#each DENSITIES as d (d)}<button aria-pressed={ui.density === d} onclick={() => setDensity(d)}>{d[0].toUpperCase() + d.slice(1)}</button>{/each}
  </div>
{/snippet}
{#snippet themes()}
  <div class="seg" role="group" aria-label="Theme">
    <button aria-pressed={!ui.light} onclick={() => ui.light && toggleTheme()}>Dark</button>
    <button aria-pressed={ui.light} onclick={() => !ui.light && toggleTheme()}>Light</button>
  </div>
{/snippet}
{#snippet notation()}
  <Select
    label="Key names"
    value={prefs.keyNotation}
    options={KEY_NOTATIONS.map((n) => ({ value: n.id, label: n.label, hint: n.example }))}
    onchange={(v) => setKeyNotation(v).catch(() => {})}
  />
{/snippet}
{#snippet order()}
  <ol>
    {#each formats as f, i (f)}
      <li>
        <span class="num faint">{i + 1}</span><span class="grow">{f.toUpperCase()}</span>
        <button class="icon" disabled={i === 0} aria-label="{f.toUpperCase()} up" onclick={() => moveFormat(i, -1)}><ArrowUp size={14} /></button>
        <button class="icon" disabled={i === formats.length - 1} aria-label="{f.toUpperCase()} down" onclick={() => moveFormat(i, 1)}><ArrowDown size={14} /></button>
      </li>
    {/each}
  </ol>
{/snippet}
{#snippet favourites()}
  {#each preferredFolders as folder (folder)}
    <div class="line path">
      <span class="grow">{folder}</span>
      <button class="icon" aria-label="Remove {folder}" title="Remove" onclick={() => ((preferredFolders = preferredFolders.filter((x) => x !== folder)), save())}><X size={14} /></button>
    </div>
  {/each}
  <div class="line">
    <FolderPicker bind:value={newPreferred} />
    <button
      disabled={!newPreferred.trim()}
      onclick={() => {
        preferredFolders = [...new Set([...preferredFolders, newPreferred.trim()])]
        newPreferred = ''
        void save()
      }}>Add</button
    >
  </div>
{/snippet}
{#snippet quarantineBox()}
  <input id="quarantine" class="wide" bind:value={quarantine} onchange={save} placeholder="In your first music folder" />
{/snippet}
{#snippet speed()}
  <Select label="Analysis speed" value={String(workers)} options={workerOptions} onchange={(v) => ((workers = Number(v)), save())} />
{/snippet}
{#snippet length()}
  <input id="seconds" type="number" min="10" max="600" bind:value={seconds} onchange={save} /> <span class="muted">seconds</span>
{/snippet}
{#snippet browser()}
  <input id="open" type="checkbox" class="switch" bind:checked={openBrowser} onchange={save} />
{/snippet}
{#snippet newVersions()}
  <input id="updates" type="checkbox" class="switch" bind:checked={checkUpdates} onchange={save} />
{/snippet}
{#snippet updateNow()}
  {#if updates.info?.version}
    <button class="primary" onclick={() => (updates.open = true)}>What's new in {updates.info.version}</button>
  {:else}
    <button onclick={lookForUpdate}>Look now</button>
    <span class="muted" role="status">
      {#if updates.error}{updates.error}{:else if updates.info?.possible}You have the newest version.{:else if updates.info}This copy can't update itself: download new versions from GitHub.{/if}
    </span>
  {/if}
{/snippet}
{#snippet portBox()}
  <input id="port" type="number" min="1" max="65535" bind:value={port} onchange={save} />
{/snippet}

<svelte:window onwheel={leave} onpointerdown={leave} onkeydown={leave} ontouchmove={leave} />
<div class="page" onscroll={scrolled}>
  <div class="both">
  <nav aria-label="Settings">
    {#each s ? PARTS : PARTS.slice(0, 2) as p (p.id)}
      <a href={href('settings', { to: p.id })} class={{ on: here === p.id }} aria-current={here === p.id ? 'true' : undefined} onclick={(e) => (e.preventDefault(), jump(p.id))}>{p.label}</a>
    {/each}
  </nav>
  <div class="col" {@attach hold}>
    <PageHeader title="Settings" subtitle="Changes are saved right away." />

    {#if failed}
      <p class="error" role="alert">The settings didn't load: {failed}</p>
      <button onclick={load}>Try again</button>
    {/if}

    <section id="folders">
      <header><h2>Music folders</h2><span class="spacer"></span><button class="primary" disabled={!roots.length} onclick={scan}><ScanSearch size={14} /> Scan now</button> <button onclick={clubCheck} title="Dropouts, long silences and bass that disappears in mono. Reads every track once that was analyzed before this check existed, so it takes about as long as the first analysis.">Club check for all tracks</button></header>
      <p class="intro">Cratewise only reads these folders. It moves a file only from the cleanup pages, after you confirm.</p>
      <ul class="roots">
        {#each roots as r (r.id)}
          <li class={{ off: !r.enabled }}>
            <input type="checkbox" class="switch" checked={r.enabled} aria-label="Scan {r.path}" title="Include in scans" onchange={(e) => setEnabled(r, (e.target as HTMLInputElement).checked)} />
            <span class="grow"><strong>{r.path}</strong><br /><span class="muted">{r.track_count.toLocaleString()} tracks, added {date(r.added_at)}{r.enabled ? '' : ', left out of scans'}</span></span>
            {#if r.enabled}<button class="ghost" onclick={() => (switching = r)}>Switch…</button>{/if}
            <button class="ghost" onclick={() => removeRoot(r)}>Forget…</button>
          </li>
        {:else}<li class="muted">No music folders yet. Add the first one below.</li>{/each}
      </ul>
      {@render row('Add a folder', 'A folder on this computer, a cloud folder or a network drive.', addFolder)}
    </section>

    <section id="display">
      <h2>Display</h2>
      {@render row('Text and spacing', 'Comfortable reads well at arm’s length; Compact shows the most rows.', density)}
      {@render row('Theme', null, themes)}
      {@render row('Key names', `A minor is shown as ${showKey('8A')}, C major as ${showKey('8B')}.`, notation)}
    </section>

    {#if s}
      <section id="copies">
        <h2>Which copy to keep</h2>
        <p class="intro">
          When you own a song more than once, Cratewise suggests the copy with the best real sound. If two are equally
          good, this decides. Use “Search again” on Duplicates to apply a change to the groups you have.
        </p>
        {@render row('Favourite formats', 'The one at the top wins.', order)}
        {@render row('Favourite folders', 'Copies in these folders win, for example your Beatport downloads.', favourites)}
      </section>

      <section id="spotify">
        <h2>Spotify</h2>
        <p class="intro">Compares your Spotify playlists with the files you own.</p>
        <SpotifyConnect />
      </section>

      <section id="sound">
        <h2>Sound models</h2>
        <SoundModels />
      </section>

      <section id="labels">
        <h2>Moods, times and set roles</h2>
        <p class="intro">Your lists. With the sound models, Cratewise guesses the ones it came with; labels you add are for you to set.</p>
        <LabelLists />
      </section>

      <section id="discogs">
        <h2>Discogs</h2>
        <DiscogsData />
      </section>

      <section id="online">
        <h2>Online services</h2>
        <OnlineServices />
      </section>

      <section id="ai">
        <h2>AI fact search</h2>
        <AiFacts />
      </section>

      <section id="edits">
        <h2>Your edits and found details</h2>
        <p class="intro">Details you changed or accepted, by where they come from. They are stored in Cratewise only.</p>
        <ValueSources />
      </section>

      {#if inDesktopApp}
        <section id="updates-part">
          <h2>Updates</h2>
          {@render row('Look for new versions', 'Once a day, at GitHub. Nothing about you or your library is sent.', newVersions, 'updates')}
          {@render row('This version', updates.info?.current ?? null, updateNow)}
        </section>
      {/if}

      <section id="advanced-part">
        <button class="fold" aria-expanded={advanced} onclick={() => (advanced = !advanced)}>
          <h2>Advanced</h2>
          <span class="muted">Speed, quarantine folder, server, file locations</span>
          <span class={['chev', { advanced }]}><ArrowDown size={14} /></span>
        </button>
        {#if s.config_error}<p class="error">The settings file has an error: {s.config_error}</p>{/if}
        {#if advanced}
          {@render row('Analysis speed', 'More at once is faster, but needs about 250 MB of memory each and slows down other programs.', speed)}
          {@render row('Seconds analyzed per track', 'Tempo and key are measured on this much from the middle of a track.', length, 'seconds')}
          {@render row('Quarantine folder', 'Removed copies are moved here, never deleted. Left empty, it is “_cratewise_quarantine” in your first music folder.', quarantineBox, 'quarantine')}
          {#if !inDesktopApp}{@render row('Open the browser on start', null, browser, 'open')}{/if}
          {@render row('Port', 'The local address of Cratewise. Change it only if another program uses it.', portBox, 'port')}
          <h3 class="files">Programs and files</h3>
          <dl class="facts">
            {#each Object.entries(s.binaries) as [name, b] (name)}
              <dt>{name}</dt>
              <dd>{#if b.path}{b.path}<br /><span class="muted">{b.version}</span>{:else}<span class="error">Not found</span>{/if}</dd>
            {/each}
            <dt>Settings file</dt><dd>{s.paths.config_file}</dd>
            <dt>Database</dt><dd>{s.paths.database}</dd>
            <dt>Logs</dt><dd>{s.paths.logs}</dd>
          </dl>
        {/if}
      </section>
    {/if}
  </div>
  </div>
</div>

<style>
  .both {
    display: grid;
    grid-template-columns: 170px minmax(0, 1fr);
    gap: var(--s-7);
  }
  nav {
    position: sticky;
    top: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    align-self: start;
    padding-top: var(--s-2);
  }
  nav a {
    padding: var(--s-2) var(--s-4);
    border-radius: var(--radius);
    color: var(--muted);
    text-decoration: none;
  }
  nav a:hover {
    background: var(--surface-2);
    color: var(--text);
  }
  nav a.on {
    background: var(--accent-row);
    color: var(--text);
  }
  .col {
    max-width: 960px;
  }
  section {
    padding: var(--s-7) 0;
    border-top: 1px solid var(--border);
  }
  section > header {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .spacer {
    flex: 1;
  }
  h2 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-4);
  }
  header h2 {
    margin: 0;
  }
  .intro {
    max-width: 62ch;
    margin: 0 0 var(--s-5);
    color: var(--muted);
  }
  header + .intro {
    margin-top: var(--s-4);
  }
  .row {
    display: grid;
    grid-template-columns: 1fr 1.15fr;
    gap: var(--s-7);
    padding: var(--s-5) 0;
  }
  .about h3,
  .about label {
    margin: 0;
    font-size: var(--t-3);
    font-weight: 600;
  }
  .about p {
    margin: var(--s-2) 0 0;
    color: var(--muted);
  }
  .control {
    min-width: 0;
  }
  .line {
    display: flex;
    align-items: flex-start;
    gap: var(--s-4);
  }
  .line > :global(:first-child) {
    flex: 1;
    min-width: 0;
  }
  .path {
    align-items: center;
    margin-bottom: var(--s-2);
  }
  .grow {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .wide {
    width: 100%;
  }
  input[type='number'] {
    width: 90px;
  }
  ol,
  .roots {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  ol {
    max-width: 260px;
    border-radius: var(--radius);
    background: var(--surface);
    padding: var(--s-2) var(--s-2) var(--s-2) var(--s-5);
  }
  ol li,
  .roots li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .roots li {
    gap: var(--s-6);
    padding: var(--s-4) 0;
  }
  .roots strong {
    font-weight: 600;
  }
  .off .grow {
    color: var(--faint);
  }
  .fold {
    width: 100%;
    min-height: 0;
    padding: 0;
    gap: var(--s-6);
    justify-content: flex-start;
    background: none;
    font-weight: 400;
  }
  .fold:hover:not(:disabled) {
    background: none;
  }
  .fold h2 {
    margin: 0;
  }
  .chev {
    margin-left: auto;
    display: inline-flex;
    transition: transform var(--slow) var(--ease);
  }
  .advanced {
    transform: rotate(180deg);
  }
  .files {
    font-size: var(--t-3);
  }
</style>
