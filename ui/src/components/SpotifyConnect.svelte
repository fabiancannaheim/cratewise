<script lang="ts">
  // Spotify setup: Client ID, the redirect URI to register, connect / disconnect.
  // Used on the Playlists page and in Settings. docs/PLAN_V2.md.
  import { ArrowRight } from '@lucide/svelte'
  import { ask } from '../lib/ask.svelte'
  import { onDestroy, onMount } from 'svelte'
  import { api, errorText, type SpotifyStatus } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import { inDesktopApp } from '../lib/desktop'

  let { onchange, onleft, guided = false }: { /** In the setup guide: one button first, then the steps, then the field. */ guided?: boolean; onchange?: (s: SpotifyStatus) => void; onleft?: () => void } = $props()

  let status = $state<SpotifyStatus | null>(null)
  let clientId = $state('')
  let error = $state<string | null>(null)
  let busy = $state(false)
  let showSteps = $state(false)
  let copied = $state(false)

  async function load() {
    try {
      status = await api.get<SpotifyStatus>('/api/spotify/status')
      if (!waiting) clientId = status.client_id
      onchange?.(status)
    } catch (e) {
      error = errorText(e)
    }
  }

  onMount(load)

  async function saveClientId() {
    error = null
    try {
      await api.put('/api/settings', { spotify: { client_id: clientId.trim() } })
      await load()
    } catch (e) {
      error = errorText(e)
    }
  }

  async function connect() {
    error = null
    busy = true
    try {
      if (clientId.trim() !== status?.client_id) await saveClientId()
      const { url } = await api.post<{ url: string }>('/api/spotify/login')
      window.location.href = url // Spotify's page; it sends the browser back here
      if (inDesktopApp) waitForLogin()
    } catch (e) {
      error = errorText(e)
      busy = false
    }
  }

  // The desktop app opens Spotify in the normal browser: look until the login arrives.
  let waiting = $state(false)
  let timer: ReturnType<typeof setInterval> | undefined
  onDestroy(() => clearInterval(timer))

  function waitForLogin() {
    waiting = true
    const until = Date.now() + 10 * 60_000
    clearInterval(timer)
    timer = setInterval(async () => {
      await load()
      if (!status?.connected && Date.now() < until) return
      stopWaiting()
    }, 2000)
  }

  function stopWaiting() {
    clearInterval(timer)
    waiting = busy = false
  }

  async function disconnect() {
    try {
      const n = (await api.get<{ source: string }[]>('/api/playlists')).filter((p) => p.source.startsWith('spotify')).length
      const what = n === 1 ? 'The playlist you imported from Spotify is' : `The ${n} playlists you imported from Spotify are`
      const said = await ask({
        title: 'Disconnect Spotify?',
        text: n ? `${what} deleted from Cratewise too: Spotify asks for that. Nothing changes on Spotify, and your files stay.` : 'Nothing changes on Spotify.',
        action: 'Disconnect',
        option: n ? { label: 'First make my own playlists of the songs I have', on: true } : undefined,
      })
      if (!said) return
      const { made } = await api.post<{ made: number }>('/api/spotify/disconnect', { keep: said === 'option' })
      if (made) toast(made === 1 ? 'One playlist is now your own.' : `${made} playlists are now your own.`)
      onleft?.()
      await load()
    } catch (e) {
      error = errorText(e)
    }
  }

  async function copyUri() {
    if (!status) return
    await navigator.clipboard.writeText(status.redirect_uri)
    copied = true
    setTimeout(() => (copied = false), 1500)
  }
</script>

{#if status}
  <div class="spotify">
    {#if status.connected}
      <p>
        <span class="tone-ok">●</span> Connected to Spotify{status.user ? ` as ${status.user}` : ''}. Cratewise only
        reads your playlists; it never changes anything in your account.
      </p>
      <button class="small" onclick={disconnect}>Disconnect</button>
    {:else}
      {#if status.needs_reconnect}<p class="tone-warn">The Client ID changed: connect again.</p>{/if}
      {#if guided && !showSteps && !clientId}
        <button class="primary big" onclick={() => (showSteps = true)}>Set up Spotify <ArrowRight size={18} /></button>
        <p class="muted">Takes a few minutes, once. Spotify asks for a Premium account.</p>
      {:else if guided}
        {#if showSteps}{@render steps()}{/if}
        {@render field()}
      {:else}
        {@render field()}
        <button class="link small" onclick={() => (showSteps = !showSteps)}>{showSteps ? 'Hide the steps' : 'How do I get a Client ID?'}</button>
        {#if showSteps}{@render steps()}{/if}
      {/if}
    {/if}
    {#if error}<p class="error">{error}</p>{/if}
  </div>
{/if}

{#snippet field()}
      <div class="row">
        <label for="spotify-client">Spotify Client ID</label>
        <input id="spotify-client" class="mono" bind:value={clientId} placeholder="32 letters and digits" spellcheck="false" />
        <button class="primary" disabled={!clientId.trim() || busy} onclick={connect}>
          {waiting ? 'Waiting for Spotify…' : busy ? 'Opening Spotify…' : 'Connect Spotify'}
        </button>
        {#if waiting}<button onclick={stopWaiting}>Cancel</button>{/if}
      </div>
{/snippet}

{#snippet steps()}
  {#if status}
        <ol class="small steps">
          <li>
            Open <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer"
              >developer.spotify.com/dashboard</a
            > and log in with your Spotify account (it needs Premium).
          </li>
          <li>Click <strong>Create app</strong>. Name: "Cratewise", description: "My music library".</li>
          <li>
            Redirect URI: paste <span class="mono uri">{status.redirect_uri}</span>
            <button class="small" onclick={copyUri}>{copied ? 'Copied' : 'Copy'}</button> and click
            <strong>Add</strong>.
          </li>
          <li>Tick <strong>Web API</strong>, accept the terms, click <strong>Save</strong>.</li>
          <li>
            Under <strong>User Management</strong>, add your own name and the e-mail address of your Spotify
            account.
          </li>
          <li>In the app's <strong>Settings</strong>, copy the <strong>Client ID</strong> and paste it {guided ? 'below' : 'above'}.</li>
        </ol>
        <p class="muted small">
          No password or secret is needed. If you ever start Cratewise on another port, add that redirect URI in
          the dashboard too.
        </p>
  {/if}
{/snippet}

<style>
  .row {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: var(--s-3);
  }
  .row input {
    width: 22rem;
  }
  .steps {
    padding-left: var(--s-6);
    line-height: 1.7;
  }
  .uri {
    background: var(--surface);
    padding: var(--s-1) var(--s-2);
    border-radius: var(--radius-sm);
  }
  p {
    margin: var(--s-2) 0;
  }
</style>
