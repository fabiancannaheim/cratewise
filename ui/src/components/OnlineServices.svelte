<script lang="ts">
  // Settings → Online services (M12, PLAN_ENRICH.md 11): each service switched on
  // separately (all off by default), the AcoustID keys (kept in the system's password
  // store, never shown again), identifying tracks, and the log of what was sent where.
  import { onMount } from 'svelte'
  import { Check, KeyRound, ScanSearch, Trash2 } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { refreshCounts } from '../lib/counts.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  type Status = {
    services: { name: string; label: string; enabled: boolean }[]
    keys: Record<string, { label: string; set: 'store' | 'env' | null }>
    identify: Record<string, number>
    requests: Record<string, number>
    user_agent: string
  }
  type Req = { id: number; at: string; service: string; what: string; track_id: number | null; status: number | null; ms: number }

  const ABOUT: Record<string, { what: string; sent: string; link: string }> = {
    acoustid: {
      what: 'Recognises a track from its sound fingerprint.',
      sent: 'the fingerprint of the first 2 minutes, the length, your keys',
      link: 'https://acoustid.org/',
    },
    musicbrainz: {
      what: 'The facts: artist, title, mix, release, label, catalogue no., year, ISRC.',
      sent: 'MusicBrainz IDs and ISRCs',
      link: 'https://musicbrainz.org/',
    },
    coverart: {
      what: 'Covers for tracks that have none.',
      sent: 'MusicBrainz release IDs',
      link: 'https://coverartarchive.org/',
    },
  }
  const KEY_HELP: Record<string, { hint: string; link: string }> = {
    acoustid_client: { hint: 'From the application you registered at AcoustID.', link: 'https://acoustid.org/' },
    acoustid_user: { hint: 'Your own key, on your AcoustID account page.', link: 'https://acoustid.org/' },
  }

  let st = $state<Status | null>(null)
  let draft = $state<Record<string, string>>({})
  let log = $state<Req[] | null>(null)

  async function load() {
    try {
      st = await api.get<Status>('/api/online')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => {
    load()
    return whenJobFinishes(() => {
      load()
      if (log) loadLog()
    })
  })

  async function toggle(name: string, on: boolean) {
    try {
      await api.put('/api/settings', { online: { [name]: on } })
      await load()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function saveKey(name: string) {
    try {
      await api.put(`/api/online/keys/${name}`, { value: draft[name] ?? '' })
      draft[name] = ''
      toast('Key saved in the system password store.')
      await load()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function removeKey(name: string) {
    if (!confirm('Remove this key from the password store?')) return
    try {
      await api.del(`/api/online/keys/${name}`)
      await load()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function identify(again = false) {
    try {
      await api.post('/api/jobs', { kind: 'identify', params: { again } })
      toast('Identifying runs in the background: see the status bar. You can keep working.')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function loadLog() {
    try {
      log = await api.get<Req[]>('/api/online/requests', { limit: 100 })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  const on = (name: string) => st?.services.find((s) => s.name === name)?.enabled ?? false
  const ready = $derived(!!st && on('musicbrainz'))
  const idn = $derived(st?.identify ?? {})
  const identified = $derived((idn.auto ?? 0) + (idn.accepted ?? 0))

  $effect(() => {
    if (st) refreshCounts()
  })
</script>

{#if st}
  <p class="muted small">
    Everything here is off until you switch it on. Never sent: your audio, file names or folders, your name or email, or
    your playlists.
  </p>
  <ul class="services">
    {#each st.services as s (s.name)}
      <li>
        <label class="switch">
          <input type="checkbox" checked={s.enabled} onchange={(e) => toggle(s.name, (e.target as HTMLInputElement).checked)} />
          <strong>{s.label}</strong>
        </label>
        <span class="small">{ABOUT[s.name].what}</span>
        <span class="small muted">Sends: {ABOUT[s.name].sent}. <a href={ABOUT[s.name].link} target="_blank" rel="noreferrer">Website</a></span>
      </li>
    {/each}
  </ul>

  <h3>AcoustID keys</h3>
  <div class="keys">
    {#each Object.entries(st.keys) as [name, k] (name)}
      <label for={`key-${name}`}>{k.label}</label>
      <div>
        {#if k.set === 'env'}
          <span class="tone-ok"><Check size={13} /> set by an environment variable</span>
        {:else}
          <div class="keyrow">
            <input
              id={`key-${name}`}
              type="password"
              autocomplete="off"
              placeholder={k.set ? '•••••••• saved (type to replace)' : 'paste the key'}
              bind:value={draft[name]}
            />
            <button class="small" disabled={!draft[name]?.trim()} onclick={() => saveKey(name)}><KeyRound size={13} /> Save</button>
            {#if k.set}<button class="small" onclick={() => removeKey(name)} aria-label={`Remove ${k.label}`}><Trash2 size={13} /></button>{/if}
          </div>
          {#if k.set}<span class="small tone-ok"><Check size={13} /> saved in the system password store</span>{/if}
        {/if}
        <div class="small muted">{KEY_HELP[name].hint} <a href={KEY_HELP[name].link} target="_blank" rel="noreferrer">Open AcoustID</a></div>
      </div>
    {/each}
  </div>

  <h3>Identify tracks</h3>
  <p class="small">
    {identified.toLocaleString()} identified · {(idn.review ?? 0).toLocaleString()} to check
    {#if idn.review}(<a href={href('review')}>Review</a>){/if}
    · {((idn.none ?? 0) + (idn.rejected ?? 0)).toLocaleString()} not found or another version · {(idn.failed ?? 0).toLocaleString()}
    failed · {(idn.not_tried ?? 0).toLocaleString()} not tried yet
  </p>
  <p class="small muted">
    Found details only fill empty or junk tags; your tags and your own edits always win. A different remix or version is never
    accepted. About 3 seconds per track (the services' speed limits).
  </p>
  <div class="btns">
    <button class="primary" disabled={!ready} onclick={() => identify(false)}><ScanSearch size={15} /> Identify new tracks</button>
    <button disabled={!ready} onclick={() => identify(true)} title="Everything you haven't confirmed or rejected yourself">Look up all again</button>
    {#if !ready}<span class="small muted">Switch on MusicBrainz (and AcoustID for tracks without ISRC) first.</span>{/if}
  </div>

  <details ontoggle={(e) => (e.target as HTMLDetailsElement).open && !log && loadLog()}>
    <summary class="small">What was sent ({Object.values(st.requests).reduce((a, b) => a + b, 0).toLocaleString()} requests)</summary>
    <p class="small muted">Identifies itself as <span class="mono">{st.user_agent}</span>. Keys are never logged.</p>
    {#if log}
      <table class="plain small">
        <thead><tr><th>When</th><th>Service</th><th>What</th><th>Track</th><th>Answer</th><th class="num">ms</th></tr></thead>
        <tbody>
          {#each log as r (r.id)}
            <tr>
              <td class="mono">{r.at.replace('T', ' ').replace('Z', '')}</td>
              <td>{r.service}</td>
              <td class="mono">{r.what}</td>
              <td>{#if r.track_id}<a href={href('library', { track: r.track_id })}>#{r.track_id}</a>{/if}</td>
              <td>{r.status ?? 'no answer'}</td>
              <td class="num">{r.ms}</td>
            </tr>
          {:else}
            <tr><td colspan="6" class="muted">Nothing sent yet.</td></tr>
          {/each}
        </tbody>
      </table>
    {/if}
  </details>
{/if}

<style>
  .services {
    list-style: none;
    margin: 0.5rem 0 1rem;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }
  .services li {
    display: grid;
    grid-template-columns: 200px 1fr;
    gap: 0.1rem 1rem;
  }
  .services li .muted {
    grid-column: 2;
  }
  .switch {
    display: inline-flex;
    gap: 0.45rem;
    align-items: center;
    grid-row: span 2;
    align-self: start;
  }
  h3 {
    font-size: 0.95rem;
    margin: 1.1rem 0 0.5rem;
  }
  .keys {
    display: grid;
    grid-template-columns: 200px 1fr;
    gap: 0.7rem 1rem;
    align-items: baseline;
  }
  .keyrow {
    display: flex;
    gap: 0.4rem;
    align-items: center;
  }
  .keyrow input {
    flex: 1;
    max-width: 24rem;
  }
  .btns {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: 0.8rem;
  }
  details table {
    width: 100%;
    margin-top: 0.4rem;
  }
  td,
  th {
    padding: 0.2rem 0.4rem;
    text-align: left;
  }
  .num {
    text-align: right;
  }
  .muted a {
    text-decoration: underline;
  }
  .small {
    font-size: 0.85rem;
  }
  @media (max-width: 700px) {
    .services li,
    .keys {
      grid-template-columns: 1fr;
    }
    .services li .muted {
      grid-column: 1;
    }
  }
</style>
