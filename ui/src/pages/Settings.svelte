<script lang="ts">
  // Settings in plain language, one topic at a time (?to=…). Every change is saved right
  // away; what only a few people need (speed, server, files) is under "Advanced".
  import { ArrowDown, ArrowUp, AudioLines, Folder, FolderPlus, ScanSearch, X } from '@lucide/svelte'
  import { onMount, type Snippet } from 'svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import OnlineServices from '../components/OnlineServices.svelte'
  import Select from '../components/Select.svelte'
  import Assistants from '../components/Assistants.svelte'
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
  import YourAnswers from '../components/YourAnswers.svelte'
  import { loadProtection, protection, setProtection } from '../lib/protection.svelte'
  import { ask } from '../lib/ask.svelte'
  import { date } from '../lib/format'
  import { KEY_NOTATIONS, showKey } from '../lib/keys'
  import { href, route } from '../lib/router.svelte'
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

  const GROUPS = [
    { name: 'Your music', parts: [
      { id: 'folders', label: 'Music folders' },
      { id: 'protect', label: 'Protect my files' },
      { id: 'answers', label: 'Your answers' },
      { id: 'copies', label: 'Which copy to keep' },
      { id: 'sound', label: 'Sound models' },
      { id: 'labels', label: 'Moods and roles' },
      { id: 'edits', label: 'Your edits' },
    ] },
    { name: 'Connections', parts: [
      { id: 'spotify', label: 'Spotify' },
      { id: 'discogs', label: 'Discogs' },
      { id: 'online', label: 'Online services' },
      { id: 'ai', label: 'AI fact search' },
      { id: 'assistants', label: 'AI assistants' },
    ] },
    { name: 'The program', parts: [
      { id: 'display', label: 'Display' },
      ...(inDesktopApp ? [{ id: 'updates-part', label: 'Updates' }] : []),
      { id: 'advanced-part', label: 'Advanced' },
    ] },
  ]
  const PARTS = GROUPS.flatMap((g) => g.parts)
  const here = $derived(PARTS.find((p) => p.id === route.params.get('to'))?.id ?? 'folders')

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

  onMount(() => void loadProtection())
  async function setProtect(box: HTMLInputElement) {
    const on = box.checked
    if (!on && !(await ask({ title: 'Let Cratewise move files?', text: 'Every move still asks you first and can be undone. Make a copy of your music on another drive before you clean up for real. A synced cloud folder is not a backup: what changes here changes there too.', action: 'Switch protection off' }))) {
      box.checked = true
      return
    }
    try {
      await setProtection(on)
      say(on ? 'Your files are protected.' : 'Protection is off.')
    } catch (e) {
      box.checked = protection.on !== false
      say(errorText(e), true)
    }
  }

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
        `${r.path}: Cratewise forgets its ${r.track_count.toLocaleString()} songs and their analysis. ` +
        'Nothing on disk is touched. You can add the folder again later: it is then analyzed anew, and your genres, labels, details and comparisons come back.',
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
      say('Club check queued: songs not checked yet are read once more.')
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
        label: n === 0 ? `Automatic (${s?.auto_workers ?? 1} at once)` : n === 1 ? 'One song at a time' : `${n} songs at once`,
      })),
  )
</script>

{#if switching}
  <SwitchFolder root={switching} onclose={() => (switching = null)} ondone={() => (load(), onrootschanged())} />
{/if}

{#snippet row(title: string, help: string | null, control: Snippet, id?: string)}
  <div class="row">
    <div class="about">
      {#if id}<label for={id}>{title}</label>{:else}<h2>{title}</h2>{/if}
      {#if help}<p>{help}</p>{/if}
    </div>
    <div class="control">{@render control()}</div>
  </div>
{/snippet}

{#snippet addFolder()}
  <div class="line"><FolderPicker bind:value={newRoot} /><button disabled={!newRoot.trim()} onclick={addRoot}><FolderPlus size={14} /> Add folder</button></div>
{/snippet}
{#snippet club()}
  <button disabled={!roots.length} onclick={clubCheck}><AudioLines size={16} /> Check all songs</button>
{/snippet}
{#snippet protect()}
  <input type="checkbox" class="switch" checked={protection.on !== false} disabled={protection.on === null} aria-label="Protect my files" onchange={(e) => setProtect(e.currentTarget)} />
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

<div class="page">
  <div class="both">
  <nav aria-label="Settings">
    {#each GROUPS as g (g.name)}
      <h2 id="set-{g.name}">{g.name}</h2>
      {#each g.parts as p (p.id)}<a href={href('settings', { to: p.id })} class={{ on: here === p.id }} aria-current={here === p.id ? 'page' : undefined}>{p.label}</a>{/each}
    {/each}
  </nav>
  <div class="col">
    {#if failed}
      <p class="error" role="alert">The settings didn't load: {failed}</p>
      <button onclick={load}>Try again</button>
    {/if}

    {#if here === 'folders'}<section>
      <header><h1>Music folders</h1><button class="primary" disabled={!roots.length} onclick={scan}><ScanSearch size={16} /> Scan now</button></header>
      <p class="intro">Cratewise only reads these folders. It moves a file only from the cleanup pages, after you confirm.</p>
      <ul class="roots">
        {#each roots as r (r.id)}
          <li class={{ off: !r.enabled }}>
            <input type="checkbox" class="switch" checked={r.enabled} aria-label="Scan {r.path}" title="Include in scans" onchange={(e) => setEnabled(r, (e.target as HTMLInputElement).checked)} />
            <Folder size={22} strokeWidth={1.6} />
            <span class="grow"><strong>{r.path}</strong><br /><span class="muted">{r.track_count.toLocaleString()} songs, added {date(r.added_at)}{r.enabled ? '' : ', left out of scans'}</span></span>
            {#if r.enabled}<button onclick={() => (switching = r)}>Switch…</button>{/if}
            <button onclick={() => removeRoot(r)}>Forget…</button>
          </li>
        {:else}<li class="muted">No music folders yet. Add the first one below.</li>{/each}
      </ul>
      {@render row('Add a folder', 'A folder on this computer, a cloud folder or a network drive.', addFolder)}
      {@render row('Club check', 'Looks for dropouts, long silences and bass that disappears in mono. It reads songs once more that were analyzed before this check existed, so it can take as long as the first analysis.', club)}
    </section>{/if}

    {#if here === 'assistants'}<section><Assistants /></section>{/if}

    {#if here === 'answers'}<section><YourAnswers /></section>{/if}

    {#if here === 'protect'}<section>
      <h1>Protect my files</h1>
      <p class="intro">
        While this is on, Cratewise moves, renames and removes none of your music files: no clean-up, no swapping for
        better copies, no tidying, no putting back. Listening, analysis, genres, playlists and the USB stick work as always.
      </p>
      {@render row('Protect my files', protection.on === false ? 'Off: files can be moved from the clean-up pages, after you confirm.' : 'On: every page only looks.', protect)}
    </section>{/if}

    {#if here === 'display'}<section>
      <h1>Display</h1>
      {@render row('Text and spacing', 'Comfortable reads well at arm’s length; Compact shows the most rows.', density)}
      {@render row('Theme', null, themes)}
      {@render row('Key names', `A minor is shown as ${showKey('8A')}, C major as ${showKey('8B')}.`, notation)}
    </section>{/if}

    {#if s}
      {#if here === 'copies'}<section>
        <h1>Which copy to keep</h1>
        <p class="intro">
          When you own a song more than once, Cratewise suggests the copy with the best real sound. If two are equally
          good, this decides. Use “Search again” on Duplicates to apply a change to the groups you have.
        </p>
        {@render row('Favourite formats', 'The one at the top wins.', order)}
        {@render row('Favourite folders', 'Copies in these folders win, for example your Beatport downloads.', favourites)}
      </section>{/if}

      {#if here === 'spotify'}<section>
        <h1>Spotify</h1>
        <p class="intro">Compares your Spotify playlists with the files you own.</p>
        <SpotifyConnect />
      </section>{/if}

      {#if here === 'sound'}<section>
        <h1>Sound models</h1>
        <SoundModels />
      </section>{/if}

      {#if here === 'labels'}<section>
        <h1>Moods, times and set roles</h1>
        <p class="intro">Your lists. With the sound models, Cratewise guesses the ones it came with; labels you add are for you to set.</p>
        <LabelLists />
      </section>{/if}

      {#if here === 'discogs'}<section>
        <h1>Discogs</h1>
        <DiscogsData />
      </section>{/if}

      {#if here === 'online'}<section>
        <h1>Online services</h1>
        <OnlineServices />
      </section>{/if}

      {#if here === 'ai'}<section>
        <h1>AI fact search</h1>
        <AiFacts />
      </section>{/if}

      {#if here === 'edits'}<section>
        <h1>Your edits and found details</h1>
        <p class="intro">Details you changed or accepted, by where they come from. They are stored in Cratewise only.</p>
        <ValueSources />
      </section>{/if}

      {#if inDesktopApp}
        {#if here === 'updates-part'}<section>
          <h1>Updates</h1>
          {@render row('Look for new versions', 'Once a day, at GitHub. Nothing about you or your library is sent.', newVersions, 'updates')}
          {@render row('This version', updates.info?.current ?? null, updateNow)}
        </section>{/if}
      {/if}

      {#if here === 'advanced-part'}<section>
        <h1>Advanced</h1>
        <p class="intro">Speed, quarantine folder, server and file locations. Most people never need these.</p>
        {#if s.config_error}<p class="error">The settings file has an error: {s.config_error}</p>{/if}
          {@render row('Analysis speed', 'More at once is faster, but needs about 250 MB of memory each and slows down other programs.', speed)}
          {@render row('Seconds analyzed per song', 'Tempo and key are measured on this much from the middle of a song.', length, 'seconds')}
          {@render row('Quarantine folder', 'Removed copies are moved here, never deleted. Left empty, it is “_cratewise_quarantine” in your first music folder.', quarantineBox, 'quarantine')}
          {#if !inDesktopApp}{@render row('Open the browser on start', null, browser, 'open')}{/if}
          {@render row('Port', 'The local address of Cratewise. Change it only if another program uses it.', portBox, 'port')}
          <h2 class="files">Programs and files</h2>
          <dl class="facts">
            {#each Object.entries(s.binaries) as [name, b] (name)}
              <dt>{name}</dt>
              <dd>{#if b.path}{b.path}<br /><span class="muted">{b.version}</span>{:else}<span class="error">Not found</span>{/if}</dd>
            {/each}
            <dt>Settings file</dt><dd>{s.paths.config_file}</dd>
            <dt>Database</dt><dd>{s.paths.database}</dd>
            <dt>Logs</dt><dd>{s.paths.logs}</dd>
          </dl>
      </section>{/if}
    {/if}
  </div>
  </div>
</div>

<style>
  .both {
    display: grid;
    grid-template-columns: 200px minmax(0, 1fr);
    gap: var(--s-9);
  }
  nav {
    position: sticky;
    top: 0;
    display: grid;
    gap: var(--s-1);
    align-self: start;
  }
  nav h2 {
    margin: var(--s-6) 0 var(--s-2);
    padding: 0 var(--s-4);
    font-size: var(--t-2);
    color: var(--muted);
  }
  nav h2:first-child {
    margin-top: var(--s-3);
  }
  nav a {
    display: flex;
    align-items: center;
    min-height: var(--control);
    padding: 0 var(--s-4);
    border-radius: var(--radius);
    color: var(--text);
    text-decoration: none;
  }
  nav a:hover {
    background: var(--surface-2);
  }
  nav a.on {
    background: var(--surface-3);
    font-weight: 600;
  }
  .col {
    max-width: 860px;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-5);
  }
  h1 {
    margin: 0 0 var(--s-5);
  }
  .intro {
    max-width: 62ch;
    margin: 0 0 var(--s-6);
    color: var(--muted);
  }
  .row {
    display: grid;
    grid-template-columns: 1fr 1.15fr;
    gap: var(--s-7);
    padding: var(--s-6) 0;
    border-top: 1px solid var(--border);
  }
  .about h2,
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
  .files {
    margin-top: var(--s-7);
    font-size: var(--t-4);
  }
</style>
