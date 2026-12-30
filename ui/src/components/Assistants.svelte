<script lang="ts">
  // The door for AI assistants (MCP, D-124): off from the start, what it lets through in plain
  // words, and how to connect one.
  import { Copy } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import Loading from './Loading.svelte'

  type Door = { on: boolean; setup: Record<string, unknown> }
  let door = $state<Door | null>(null)
  let failed = $state<string | null>(null)
  const setup = $derived(door ? JSON.stringify(door.setup, null, 2) : '')

  async function load() {
    failed = null
    try {
      door = await api.get<Door>('/api/assistants')
    } catch (e) {
      failed = errorText(e)
    }
  }
  onMount(() => void load())

  async function turn(box: HTMLInputElement) {
    const on = box.checked
    try {
      await api.put('/api/assistants', { on })
      if (door) door.on = on
      toast(on ? 'Assistants may look at your library now.' : 'Assistants see nothing any more.')
    } catch (e) {
      box.checked = !on
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(setup)
      toast('Copied.')
    } catch {
      toast("Couldn't copy to the clipboard.", { tone: 'error' })
    }
  }
</script>

<h1>AI assistants</h1>
<p class="lead">
  Let an assistant such as Claude search your library, suggest genres and draft playlists while you talk to it.
  Cratewise works fully without one.
</p>
{#if failed || !door}
  <Loading error={failed} onretry={load} />
{:else}
  <div class="part">
    <div>
      <label for="assistants">Let assistants in</label>
      <p>{door.on ? 'On: a connected assistant can look and suggest.' : 'Off: assistants see nothing.'}</p>
    </div>
    <input id="assistants" type="checkbox" class="switch" checked={door.on} onchange={(e) => turn(e.currentTarget)} />
  </div>
  <div class="part facts">
    <div>
      <h2>What it receives</h2>
      <p>
        Artist, title, album, label, year, genres, tempo, key and energy of songs, your genre tree, your taste scales, and
        playlists you made here. <strong>An assistant that runs in the cloud gets all it reads sent to its company.</strong>
      </p>
      <p>Never: folders and file names, comments, keys and passwords, or playlists from Spotify.</p>
    </div>
    <div>
      <h2>What it can do</h2>
      <p>
        Suggest. Genres and playlists wait on <a href={href('review')}>Your ear</a> until you decide, and you can undo that.
        It can't delete or move files, or answer for you.
      </p>
    </div>
  </div>
  {#if door.on}
    <div class="setup">
      <div class="part">
        <div>
          <h2>Connect one</h2>
          <p>
            In Claude's desktop app: Settings, Developer, Edit config. Put this into the file and restart the app. Other
            assistants that know “MCP” take the same lines. If the file already lists servers, add only the “cratewise” part.
          </p>
        </div>
        <button onclick={copy}><Copy size={16} /> Copy</button>
      </div>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls sideways) -->
      <pre tabindex="0" role="region" aria-label="Lines for the assistant's settings file">{setup}</pre>
    </div>
  {/if}
{/if}

<style>
  p {
    margin: 0;
    color: var(--muted);
  }
  strong {
    font-weight: 600;
    color: var(--text);
  }
  .lead {
    margin-bottom: var(--s-6);
  }
  .part {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
    padding: var(--s-5) 0;
    border-top: 1px solid var(--border);
  }
  .facts {
    display: grid;
    grid-template-columns: 3fr 2fr;
    align-items: start;
    gap: var(--s-8);
  }
  .facts p + p {
    margin-top: var(--s-4);
  }
  label {
    font-size: var(--t-3);
    font-weight: 600;
  }
  pre {
    margin: 0;
    padding: var(--s-5);
    overflow-x: auto;
    border-radius: var(--radius);
    background: var(--surface-2);
    font-size: var(--t-2);
  }
</style>
