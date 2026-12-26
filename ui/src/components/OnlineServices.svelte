<script lang="ts">
  // Settings → Online services (M12, PLAN_ENRICH.md 11): each service switched on
  // separately (all off by default), the AcoustID keys (kept in the system's password
  // store, never shown again), identifying tracks, and the log of what was sent where.
  // A pasted key is saved as soon as the field is left (or Enter, or Save), and when
  // the page is left with a key still typed in: nothing typed is ever lost.
  import { ask } from '../lib/ask.svelte'
  import { onMount } from 'svelte'
  import { Check, CircleAlert, KeyRound, LoaderCircle, ScanSearch, ShieldCheck, Trash2 } from '@lucide/svelte'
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
    acoustid_user: {
      hint: 'Your own key: log in at AcoustID (free account), it’s on your account page. Required from 1 January 2027.',
      link: 'https://acoustid.org/',
    },
  }

  let st = $state<Status | null>(null)
  let draft = $state<Record<string, string>>({})
  let saving = $state<Record<string, boolean>>({})
  let keyError = $state<Record<string, string>>({})
  let check = $state<{ state: 'idle' | 'busy' | 'ok' | 'bad'; text: string }>({ state: 'idle', text: '' })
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
    const stop = whenJobFinishes(() => {
      load()
      if (log) loadLog()
    })
    return () => {
      stop()
      // Leaving the page with a key typed but not saved yet: save it anyway.
      for (const [name, value] of Object.entries(draft)) {
        if (value?.trim() && !saving[name]) api.put(`/api/online/keys/${name}`, { value }).catch(() => {})
      }
    }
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
    const value = (draft[name] ?? '').trim()
    if (!value || saving[name]) return
    saving[name] = true
    keyError[name] = ''
    try {
      await api.put(`/api/online/keys/${name}`, { value })
      if ((draft[name] ?? '').trim() === value) draft[name] = ''
      await load()
      // Both keys there: ask AcoustID right away whether it takes them.
      if (on('acoustid') && st && Object.values(st.keys).every((k) => k.set)) await checkKey()
      else toast('Key saved in the system password store.')
    } catch (e) {
      keyError[name] = errorText(e)
    } finally {
      saving[name] = false
    }
  }

  async function checkKey() {
    check = { state: 'busy', text: 'Asking AcoustID…' }
    try {
      const r = await api.post<{ message: string }>('/api/online/keys/check', {})
      check = { state: 'ok', text: r.message }
    } catch (e) {
      check = { state: 'bad', text: errorText(e) }
    }
  }

  async function removeKey(name: string) {
    if (!(await ask({ title: 'Remove this key?', text: 'It is deleted from your system’s password store. You can enter it again later.', action: 'Remove key', danger: true }))) return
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
      toast('Identifying runs in the background: progress is shown on the left. You can keep working.')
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
  const keyMissing = $derived(!!st && on('acoustid') && Object.values(st.keys).some((k) => !k.set))
  const ready = $derived(!!st && on('musicbrainz') && !keyMissing)
  const idn = $derived(st?.identify ?? {})
  const sent = $derived(Object.values(st?.requests ?? {}).reduce((a, b) => a + b, 0))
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
        <label class="service">
          <input type="checkbox" class="switch" checked={s.enabled} onchange={(e) => toggle(s.name, (e.target as HTMLInputElement).checked)} />
          <strong>{s.label}</strong>
        </label>
        <span class="small">{ABOUT[s.name].what}</span>
        <span class="small muted">Sends: {ABOUT[s.name].sent}. <a href={ABOUT[s.name].link} target="_blank" rel="noreferrer">Website</a></span>
      </li>
    {/each}
  </ul>

  {#if on('acoustid')}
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
              spellcheck="false"
              placeholder={k.set ? '•••••••• saved (paste to replace)' : 'paste the key'}
              bind:value={draft[name]}
              onchange={() => saveKey(name)}
              onkeydown={(e) => e.key === 'Enter' && saveKey(name)}
            />
            <button class="small" disabled={!draft[name]?.trim() || saving[name]} onclick={() => saveKey(name)}>
              {#if saving[name]}<LoaderCircle size={13} class="spin" />{:else}<KeyRound size={13} />{/if} Save
            </button>
            {#if k.set}<button class="small" onclick={() => removeKey(name)} aria-label={`Remove ${k.label}`}><Trash2 size={13} /></button>{/if}
          </div>
          {#if keyError[name]}
            <span class="small tone-bad" role="alert"><CircleAlert size={13} /> Not saved: {keyError[name]}</span>
          {:else if k.set}
            <span class="small tone-ok"><Check size={13} /> saved in the system password store</span>
          {/if}
          {#if name === 'acoustid_user' && on('acoustid') && Object.values(st.keys).every((x) => x.set)}
            <div class="check small">
              <button class="small" disabled={check.state === 'busy'} onclick={checkKey}><ShieldCheck size={13} /> Check key</button>
              {#if check.state === 'busy'}<span class="muted" aria-live="polite">{check.text}</span>
              {:else if check.state === 'ok'}<span class="tone-ok" aria-live="polite"><Check size={13} /> {check.text}</span>
              {:else if check.state === 'bad'}<span class="tone-bad" role="alert"><CircleAlert size={13} /> {check.text}</span>{/if}
            </div>
          {/if}
        {/if}
        <div class="small muted">{KEY_HELP[name].hint} <a href={KEY_HELP[name].link} target="_blank" rel="noreferrer">Open AcoustID</a></div>
      </div>
    {/each}
  </div>
  {/if}

  <h3>Identify tracks</h3>
  <dl class="counts">
    <div><dd>{identified.toLocaleString()}</dd><dt>identified</dt></div>
    <div><dd>{(idn.review ?? 0).toLocaleString()}</dd><dt>{#if idn.review}<a href={href('review', { tab: 'recordings' })}>to check</a>{:else}to check{/if}</dt></div>
    <div><dd>{((idn.none ?? 0) + (idn.rejected ?? 0)).toLocaleString()}</dd><dt>not found</dt></div>
    {#if idn.failed}<div><dd>{idn.failed.toLocaleString()}</dd><dt>failed</dt></div>{/if}
    <div><dd>{(idn.not_tried ?? 0).toLocaleString()}</dd><dt>not tried yet</dt></div>
  </dl>
  <p class="small muted">
    Found details only fill empty or junk tags; your tags and your own edits always win. A different remix or version is never
    accepted. About 3 seconds per track (the services' speed limits).
  </p>
  <div class="btns">
    <button class="primary" disabled={!ready} onclick={() => identify(false)}><ScanSearch size={15} /> Identify new tracks</button>
    <button disabled={!ready} onclick={() => identify(true)} title="Everything you haven't confirmed or rejected yourself">Look up all again</button>
    {#if keyMissing}<span class="small muted">Paste both AcoustID keys above first (or switch AcoustID off).</span>
    {:else if !ready}<span class="small muted">Switch on MusicBrainz first. AcoustID also finds tracks by their sound.</span>{/if}
  </div>

  <details ontoggle={(e) => (e.target as HTMLDetailsElement).open && !log && loadLog()}>
    <summary class="small">What was sent ({sent.toLocaleString()} {sent === 1 ? 'request' : 'requests'})</summary>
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
  .counts {
    display: flex;
    gap: var(--s-7);
    margin: 0;
  }
  .counts dd {
    margin: 0;
    font-size: var(--t-5);
    font-weight: 600;
  }
  .counts dt {
    color: var(--muted);
  }
  .services {
    list-style: none;
    margin: var(--s-3) 0 var(--s-5);
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
  }
  .services li {
    display: grid;
    grid-template-columns: 200px 1fr;
    gap: var(--s-1) var(--s-5);
  }
  .services li .muted {
    grid-column: 2;
  }
  .service {
    display: inline-flex;
    gap: var(--s-3);
    align-items: center;
    grid-row: span 2;
    align-self: start;
  }
  h3 {
    font-size: var(--t-3);
    margin: var(--s-6) 0 var(--s-3);
  }
  .keys {
    display: grid;
    grid-template-columns: 200px 1fr;
    gap: var(--s-4) var(--s-5);
    align-items: baseline;
  }
  .keyrow {
    display: flex;
    gap: var(--s-3);
    align-items: center;
  }
  .keyrow input {
    flex: 1;
    max-width: 24rem;
  }
  .check {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
    margin-top: var(--s-2);
  }
  .check span,
  .tone-bad,
  .tone-ok {
    display: inline-flex;
    gap: var(--s-2);
    align-items: center;
  }
  :global(.spin) {
    animation: spin var(--slow) linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .btns {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: var(--s-5);
  }
  details table {
    width: 100%;
    margin-top: var(--s-3);
  }
  td,
  th {
    padding: var(--s-1) var(--s-3);
    text-align: left;
  }
  .num {
    text-align: right;
  }
  .muted a {
    text-decoration: underline;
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
