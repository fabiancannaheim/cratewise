<script lang="ts">
  // Playlists → USB stick for Pioneer players (M18, docs/PLAN_USB.md 5): choose playlists
  // and a stick, see what would happen on the stick, export, read the report.
  import { CircleCheck, TriangleAlert, Usb } from '@lucide/svelte'
  import { untrack } from 'svelte'
  import { api, errorText, type Job, type Playlist } from '../lib/api'
  import { bytes, count } from '../lib/format'
  import { ACTIVE, eta, jobState } from '../lib/jobs.svelte'
  import { usb, usbSummary, type Stick, type UsbPreview, type UsbResult } from '../lib/usb.svelte'
  import Dialog from './Dialog.svelte'

  let lists = $state<Playlist[] | null>(null)
  let sticks = $state<Stick[] | null>(null)
  let chosen = $state('')
  let preview = $state<UsbPreview | null>(null)
  let error = $state<string | null>(null)
  let jobId = $state<number | null>(null)
  let starting = $state(false)

  const stick = $derived(sticks?.find((s) => s.path === chosen && !s.problem) ?? null)
  const job = $derived<Job | null>(jobId === null ? null : (jobState.jobs.find((j) => j.id === jobId) ?? null))
  const running = $derived(jobId !== null && (!job || ACTIVE.includes(job.status)))
  const result = $derived(job?.status === 'completed' ? (job.result as unknown as UsbResult) : null)
  const plural = (n: number, one: string) => `${count(n)} ${one}${n === 1 ? '' : 's'}`

  // An export that already runs is shown again when the dialog is opened again.
  $effect(() => {
    if (!usb.open) return
    untrack(opened) // once per opening, not on every job update
    const timer = setInterval(findSticks, 2500) // a stick plugged in now just appears
    return () => clearInterval(timer)
  })

  function opened() {
    error = null
    jobId = jobState.jobs.find((j) => j.kind === 'usb_export' && ACTIVE.includes(j.status))?.id ?? null
    api.get<Playlist[]>('/api/playlists').then(
      (l) => (lists = l),
      (e) => (error = errorText(e)),
    )
    findSticks()
  }

  async function findSticks() {
    if (running) return
    try {
      sticks = await api.get<Stick[]>('/api/usb/sticks')
      const usable = sticks.filter((s) => !s.problem)
      if (!usable.some((s) => s.path === chosen)) chosen = usable.length === 1 ? usable[0].path : ''
    } catch (e) {
      error = errorText(e)
    }
  }

  // What would happen, worked out again after every change; late answers are dropped.
  let asked = 0
  $effect(() => {
    const body = { playlists: [...usb.picked], stick: stick?.path ?? null }
    if (!usb.open || running) return
    const mine = ++asked
    if (!body.playlists.length) {
      preview = null
      return
    }
    api.post<UsbPreview>('/api/usb/preview', body).then(
      (p) => mine === asked && ((preview = p), (error = null)),
      (e) => mine === asked && ((preview = null), (error = errorText(e))),
    )
  })

  function toggle(id: number) {
    usb.picked = usb.picked.includes(id) ? usb.picked.filter((i) => i !== id) : [...usb.picked, id]
  }

  async function start() {
    if (!stick) return
    starting = true
    error = null
    try {
      const j = await api.post<Job>('/api/jobs', {
        kind: 'usb_export',
        params: { stick: stick.path, stick_id: stick.id, playlists: usb.picked },
      })
      jobId = j.id
    } catch (e) {
      error = errorText(e)
    } finally {
      starting = false
    }
  }

  async function cancel() {
    if (jobId === null) return
    try {
      await api.post(`/api/jobs/${jobId}/cancel`, {})
    } catch (e) {
      error = errorText(e)
    }
  }

  const facts = (r: UsbResult): [string, number][] => [
    ['Copied', r.copied],
    ['Already there', r.already_there],
    ['Removed', r.removed],
    ['Beat grids from Rekordbox', r.grids_rekordbox],
    ['Beat grids by Cratewise', r.grids_own],
  ]

  const close = () => (usb.open = false)
  const again = () => ((jobId = null), findSticks())

  const share = (n: number) => (stick ? `${Math.min(100, (100 * n) / stick.total_bytes)}%` : '0')
  const used = $derived(stick ? stick.total_bytes - stick.free_bytes : 0)
  const pct = $derived(job?.total ? (100 * job.done) / job.total : 0)
  const ready = $derived(!!stick && !!preview?.tracks && !!preview.changes?.fits && !starting)
</script>

{#snippet names(title: string, items: string[])}
  {#if items.length}
    <details>
      <summary><TriangleAlert size={14} /> {title}</summary>
      <ul>
        {#each items as n, i (i)}<li>{n}</li>{/each}
      </ul>
    </details>
  {/if}
{/snippet}

{#if usb.open}
  <Dialog title={result ? 'Ready to play' : running ? 'Exporting…' : 'Export to USB'} width="40rem" onclose={close}>
    {#if running}
      <p class="now">{job?.message ?? 'Preparing…'}</p>
      <div class="progress" role="progressbar" aria-label="Export" aria-valuemin="0" aria-valuemax="100" aria-valuenow={Math.round(pct)}>
        <div style:width="{pct}%"></div>
      </div>
      <p class="muted">
        {#if job?.total}{count(job.done)} of {plural(job.total, 'track')} {eta(job)}. {/if}Keep the stick plugged in. You
        can close this window and keep working.
      </p>
    {:else if result}
      <p class="done"><CircleCheck size={20} /> <span><strong>{result.stick}</strong>: {usbSummary(result)}</span></p>
      <dl class="facts">
        {#each facts(result) as [name, n] (name)}
          {#if n}<div><dt>{name}</dt><dd>{count(n)}</dd></div>{/if}
        {/each}
      </dl>
      {@render names(`${plural(result.without_grid.length, 'track')} without beat grid: quantize and sync won't work on them`, result.without_grid)}
      {@render names(`${plural(result.unplayable.length, 'track')} left out: the player can't play the format`, result.unplayable)}
      {@render names(`${plural(result.too_big.length, 'track')} left out: larger than 4 GB`, result.too_big)}
      {#if result.failed}
        <p class="tone-warn">{plural(result.failed, 'track')} couldn't be read. <a href="#/jobs" onclick={close}>Jobs</a> has the reasons.</p>
      {/if}
      <p class="muted">Eject the stick on this computer before you pull it out.</p>
    {:else}
      <p class="muted">For Pioneer players such as the XDJ-1000MK2. New and not yet proven on a real player: try the stick before a gig.</p>
      {#if job}<p class="error" role="alert">{job.message ?? 'The export stopped.'}</p>{/if}
      <h3>Stick</h3>
      {#if sticks === null}
        <p class="muted">Looking for USB sticks…</p>
      {:else if !sticks.length}
        <div class="none"><Usb size={28} /><p>Plug in a USB stick. It appears here by itself.</p></div>
      {:else}
        <div class="sticks" role="radiogroup" aria-label="Stick">
          {#each sticks as s (s.path)}
            <label class={['stick', chosen === s.path && 'on', s.problem && 'off']}>
              <input type="radio" name="stick" value={s.path} bind:group={chosen} disabled={!!s.problem} />
              <span class="dot" aria-hidden="true"></span>
              <span class="what">
                <span class="name">{s.name}</span>
                {#if s.problem}<span class="why">{s.problem}</span>
                {:else}<span class="muted where" title={s.path}>{s.name === s.path ? '' : `${s.path} · `}{s.made_by === 'cratewise' ? `has ${s.playlists.join(', ') || 'an unfinished export'}` : 'no playlists yet'}</span>{/if}
              </span>
              {#if !s.problem}<span class="free">{bytes(s.free_bytes)} free</span>{/if}
            </label>
          {/each}
        </div>
      {/if}

      <h3>Playlists</h3>
      {#if lists && !lists.length}
        <p class="muted">Import a playlist first.</p>
      {:else}
        <div class="lists">
          {#each lists ?? [] as p (p.id)}
            {@const owned = p.counts ? p.counts.owned + p.counts.owned_edit : 0}
            <label>
              <input type="checkbox" checked={usb.picked.includes(p.id)} onchange={() => toggle(p.id)} />
              <span class="name">{p.name}</span>
              <span class="muted">{count(owned)} of {plural(p.track_count, 'track')}</span>
            </label>
          {/each}
        </div>
      {/if}

      {#if preview && stick && preview.changes}
        {@const c = preview.changes}
        <h3>Room on the stick</h3>
        <div class="room" aria-hidden="true">
          <span class="used" style:width={share(used)}></span>
          <span class={['new', !c.fits && 'over']} style:width={share(c.copy_bytes)}></span>
        </div>
        <p class="plan">
          <strong>{plural(preview.tracks, 'track')}</strong>
          {#if c.copy_tracks}· {count(c.copy_tracks)} to copy ({bytes(c.copy_bytes)}){:else}· all files are already there{/if}
          · {bytes(Math.max(0, stick.free_bytes - c.copy_bytes))} left after that
          {#if c.remove_tracks}· {count(c.remove_tracks)} no longer needed, removed from the stick{/if}
        </p>
        {#if !c.fits}<p class="error">That doesn't fit. Choose fewer playlists or a bigger stick.</p>{/if}
        {#if stick.made_by === 'cratewise'}<p class="muted">The stick will hold exactly the playlists ticked above.</p>{/if}
      {/if}
      {#if preview}
        {@render names(`${plural(preview.swapped.length, 'track')}: your best file won't play on this player (FLAC, ALAC), so another copy is used`, preview.swapped)}
        {@render names(`${plural(preview.unplayable.length, 'track')} left out: the player can't play the format`, preview.unplayable)}
        {@render names(`${plural(preview.without_bpm.length, 'track')} not analyzed yet: no beat grid`, preview.without_bpm)}
      {/if}
      {#if error}<p class="error" role="alert">{error}</p>{/if}
    {/if}

    {#snippet buttons()}
      {#if running}
        <button onclick={cancel}>Stop</button>
        <button class="primary" onclick={close}>Keep working</button>
      {:else if result}
        <button onclick={again}>Export more</button>
        <button class="primary" onclick={close}>Done</button>
      {:else}
        <button onclick={close}>Cancel</button>
        <button class="primary" disabled={!ready} onclick={start}>{preview?.tracks ? `Export ${plural(preview.tracks, 'track')}` : 'Export'}</button>
      {/if}
    {/snippet}
  </Dialog>
{/if}

<style>
  h3 {
    margin: var(--s-6) 0 var(--s-4);
    font-size: var(--t-4);
  }
  h3:first-of-type {
    margin-top: 0;
  }
  p {
    margin: var(--s-4) 0;
  }
  .none {
    display: grid;
    justify-items: center;
    gap: var(--s-3);
    padding: var(--s-7);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius-lg);
    color: var(--muted);
  }
  .none p {
    margin: 0;
  }
  .sticks {
    display: grid;
    gap: var(--s-3);
  }
  .stick {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    background: var(--surface-3);
  }
  .stick.on {
    background: var(--accent-row);
    outline: 1px solid var(--accent);
  }
  .stick:focus-within {
    outline: 2px solid var(--accent);
  }
  .stick.off {
    background: var(--surface);
  }
  .stick input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
  }
  .dot {
    flex: none;
    width: 16px;
    height: 16px;
    border: 2px solid var(--muted);
    border-radius: var(--r-full);
  }
  .on .dot {
    border: 5px solid var(--accent);
  }
  .off .dot {
    border-color: var(--border-strong);
  }
  .where {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .what {
    display: grid;
    flex: 1;
    min-width: 0;
    gap: var(--s-1);
  }
  .name {
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .name .muted {
    font-weight: 400;
  }
  .why {
    color: var(--warn);
    font-size: var(--t-3);
  }
  .free {
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .lists {
    max-height: 30vh;
    overflow: auto;
    border-radius: var(--radius);
    background: var(--well);
  }
  .lists label {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
    padding: var(--s-2) var(--s-5);
  }
  .lists label:hover {
    background: var(--surface-3);
  }
  .lists .name {
    flex: 1;
    font-weight: 400;
  }
  .room {
    display: flex;
    height: 10px;
    overflow: hidden;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .room .used {
    background: var(--faint);
  }
  .room .new {
    min-width: 2px;
    background: var(--accent);
    transition: width var(--slow) var(--ease);
  }
  .room .new.over {
    background: var(--bad-fill);
  }
  details {
    margin: var(--s-4) 0;
    color: var(--warn);
  }
  summary {
    cursor: pointer;
  }
  summary :global(svg) {
    vertical-align: -2px;
  }
  details ul {
    max-height: 9rem;
    margin: var(--s-3) 0;
    padding-left: var(--s-7);
    overflow: auto;
    color: var(--text);
  }
  .now {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .done {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    font-size: var(--t-5);
  }
  .done :global(svg) {
    color: var(--ok);
  }
  .facts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-5) var(--s-7);
    margin: var(--s-6) 0;
  }
  .facts dt {
    color: var(--muted);
    font-size: var(--t-2);
  }
  .facts dd {
    margin: 0;
    font-size: var(--t-6);
    font-variant-numeric: tabular-nums;
  }
</style>
