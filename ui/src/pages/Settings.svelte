<script lang="ts">
  import PageHeader from '../components/PageHeader.svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Root, type Settings } from '../lib/api'
  import { date } from '../lib/format'
  import { KEY_NOTATIONS, showKey, type KeyNotation } from '../lib/keys'
  import { prefs, setKeyNotation } from '../lib/prefs.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import SpotifyConnect from '../components/SpotifyConnect.svelte'
  import ValueSources from '../components/ValueSources.svelte'
  import OnlineServices from '../components/OnlineServices.svelte'

  let { onrootschanged }: { onrootschanged: () => void } = $props()

  let roots = $state<Root[]>([])
  let s = $state<Settings | null>(null)
  let newRoot = $state('')

  // Editable copies of config values.
  let workers = $state(0)
  let seconds = $state(90)
  let quarantine = $state('')
  let port = $state(8765)
  let openBrowser = $state(true)
  let formats = $state('')
  let preferredFolders = $state<string[]>([])
  let newPreferred = $state('')

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function load() {
    try {
      ;[roots, s] = await Promise.all([api.get<Root[]>('/api/roots'), api.get<Settings>('/api/settings')])
      if (s.config) {
        workers = s.config.analysis.workers
        seconds = s.config.analysis.analyze_seconds
        quarantine = s.config.library.quarantine_dir
        port = s.config.server.port
        openBrowser = s.config.server.open_browser
        formats = s.config.cleanup.preferred_formats.join(', ')
        preferredFolders = [...s.config.cleanup.preferred_folders]
      }
    } catch (e) {
      say(errorText(e), true)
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
    const ok = confirm(
      `Forget ${r.path}?\n\nCratewise forgets its ${r.track_count} tracks and their analysis. ` +
        'Nothing on disk is touched; you can add the folder again later (it would need a new analysis).',
    )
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
      say('Scan and analysis queued: see the status bar.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function save() {
    try {
      const before = s?.config?.server.port
      s = await api.put<Settings>('/api/settings', {
        analysis: { workers: Number(workers), analyze_seconds: Number(seconds) },
        library: { quarantine_dir: quarantine.trim() },
        server: { port: Number(port), open_browser: openBrowser },
        cleanup: {
          preferred_formats: formats
            .split(',')
            .map((x) => x.trim().toLowerCase().replace(/^\./, ''))
            .filter(Boolean),
          preferred_folders: preferredFolders,
        },
      })
      say(before !== Number(port) ? 'Saved. The new port is used after restarting Cratewise.' : 'Saved.')
    } catch (e) {
      say(errorText(e), true)
    }
  }
</script>

<div class="page">
  <PageHeader title="Settings" />

  <section class="card">
    <h2>Music folders</h2>
    <p class="muted small">Cratewise only reads these folders. Files are only ever changed from the Cleanup pages, after you confirm.</p>
    <table class="plain">
      <thead><tr><th>Folder</th><th>Tracks</th><th>Added</th><th>Scan</th><th><span class="sr-only">Actions</span></th></tr></thead>
      <tbody>
        {#each roots as r (r.id)}
          <tr class={{ off: !r.enabled }}>
            <td class="mono">{r.path}</td>
            <td>{r.track_count.toLocaleString()}</td>
            <td class="muted">{date(r.added_at)}</td>
            <td>
              <label
                ><input
                  type="checkbox"
                  checked={r.enabled}
                  onchange={(e) => setEnabled(r, (e.target as HTMLInputElement).checked)}
                /> included</label
              >
            </td>
            <td><button class="small" onclick={() => removeRoot(r)}>Forget…</button></td>
          </tr>
        {:else}
          <tr><td colspan="5" class="muted">No music folders yet.</td></tr>
        {/each}
      </tbody>
    </table>
    <div class="add">
      <FolderPicker bind:value={newRoot} />
      <button disabled={!newRoot.trim()} onclick={addRoot}>Add folder</button>
      <button class="primary" disabled={!roots.length} onclick={scan}>Scan now</button>
    </div>
  </section>

  {#if s}
    <section class="card">
      <h2>Analysis</h2>
      {#if s.config_error}<p class="error">config.toml has an error: {s.config_error}</p>{/if}
      <div class="form">
        <label for="workers">Parallel workers</label>
        <div>
          <input id="workers" type="number" min="0" max="64" bind:value={workers} />
          <span class="muted small"
            >0 = automatic ({s.auto_workers} on this computer). More is faster but makes the computer busier and needs
            ~250 MB memory each.</span
          >
        </div>
        <label for="seconds">Seconds analyzed per track</label>
        <div>
          <input id="seconds" type="number" min="10" max="600" bind:value={seconds} />
          <span class="muted small">BPM and key use this much from the middle of each track.</span>
        </div>
      </div>

      <h2>Cleanup</h2>
      <div class="form">
        <label for="quarantine">Quarantine folder</label>
        <div>
          <input id="quarantine" class="wide" bind:value={quarantine} placeholder="(automatic)" />
          <div class="muted small">
            Where removed duplicates are moved (never deleted). Empty = a <span class="mono">_cratewise_quarantine</span>
            folder inside your first music folder.
          </div>
        </div>
      </div>

      <h2>Which copy to keep</h2>
      <p class="muted small">
        When Cratewise suggests which file of a duplicate group to keep, real lossless and higher quality always win
        first. These settings break the remaining ties. Click "Save settings", then "Search again" on the Duplicates
        page.
      </p>
      <div class="form">
        <label for="formats">Preferred formats</label>
        <div>
          <input id="formats" class="wide" bind:value={formats} placeholder="aiff, flac, wav, mp3" />
          <div class="muted small">Best first, separated by commas.</div>
        </div>
        <span>Preferred folders</span>
        <div>
          {#each preferredFolders as folder, i (folder)}
            <div class="pref">
              <span class="mono">{folder}</span>
              <button class="small link" onclick={() => (preferredFolders = preferredFolders.filter((_, k) => k !== i))}
                >remove</button
              >
            </div>
          {/each}
          <div class="add-pref">
            <FolderPicker bind:value={newPreferred} />
            <button
              disabled={!newPreferred.trim()}
              onclick={() => {
                preferredFolders = [...new Set([...preferredFolders, newPreferred.trim()])]
                newPreferred = ''
              }}>Add</button
            >
          </div>
          <div class="muted small">Files inside these folders are preferred, e.g. your Beatport download folder.</div>
        </div>
      </div>

      <h2>Server</h2>
      <div class="form">
        <label for="port">Port</label>
        <div><input id="port" type="number" min="1" max="65535" bind:value={port} /></div>
        <label for="open">Open browser on start</label>
        <div><input id="open" type="checkbox" bind:checked={openBrowser} /></div>
      </div>
      <div class="save"><button class="primary" onclick={save}>Save settings</button></div>
    </section>

    <section class="card">
      <h2>Spotify</h2>
      <p class="muted small">To compare Spotify playlists with your library (Playlists page).</p>
      <SpotifyConnect />
    </section>

    <section class="card" id="online">
      <h2>Online services</h2>
      <OnlineServices />
    </section>

    <section class="card">
      <h2>Your edits and found details</h2>
      <p class="muted small">Details you changed, and suggestions you accepted, per source. Stored in Cratewise only.</p>
      <ValueSources />
    </section>

    <section class="card">
      <h2>Display</h2>
      <div class="form">
        <label for="notation">Key notation</label>
        <div>
          <select
            id="notation"
            value={prefs.keyNotation}
            onchange={(e) => setKeyNotation((e.target as HTMLSelectElement).value as KeyNotation).catch(() => {})}
          >
            {#each KEY_NOTATIONS as n (n.id)}<option value={n.id}>{n.label}: {n.example}</option>{/each}
          </select>
          <div class="muted small">
            How keys are shown everywhere. A minor is {showKey('8A')} · C major is {showKey('8B')}. Saved right away.
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>Tools and files</h2>
      <dl class="facts">
        {#each Object.entries(s.binaries) as [name, b] (name)}
          <dt>{name}</dt>
          <dd>
            {#if b.path}<span class="mono">{b.path}</span><br /><span class="muted small">{b.version}</span>{:else}<span
                class="error">not found</span
              >{/if}
          </dd>
        {/each}
        <dt>Settings file</dt>
        <dd class="mono">{s.paths.config_file}</dd>
        <dt>Database</dt>
        <dd class="mono">{s.paths.database}</dd>
        <dt>Logs</dt>
        <dd class="mono">{s.paths.logs}</dd>
      </dl>
    </section>
  {/if}
</div>

<style>
  section {
    margin-bottom: 1rem;
    max-width: 980px;
  }
  section h2:first-child {
    margin-top: 0;
  }
  .small {
    font-size: 0.85rem;
  }
  .add {
    display: grid;
    grid-template-columns: 1fr auto auto;
    gap: 0.5rem;
    margin-top: 0.75rem;
    align-items: start;
  }
  tr.off td {
    opacity: 0.55;
  }
  .form {
    display: grid;
    grid-template-columns: 220px 1fr;
    gap: 0.6rem 1rem;
    align-items: baseline;
  }
  .form input[type='number'] {
    width: 90px;
    margin-right: 0.5rem;
  }
  .wide {
    width: 100%;
  }
  .save {
    margin-top: 1rem;
  }
  .pref {
    display: flex;
    gap: 0.5rem;
    align-items: baseline;
  }
  .add-pref {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 0.5rem;
    align-items: start;
    margin-top: 0.3rem;
  }
</style>
