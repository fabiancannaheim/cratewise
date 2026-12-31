<script lang="ts">
  // USB stick for Pioneer players (M18, docs/PLAN_USB.md 5; a page since M22): tick playlists on
  // the left; on the right the stick, what would happen on it, the export and its report.
  import { CircleCheck, TriangleAlert, Usb } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Job, type Playlist } from '../lib/api'
  import { bytes, count, plural } from '../lib/format'
  import Loading from '../components/Loading.svelte'
  import Mosaic from '../components/Mosaic.svelte'
  import { ListMusic } from '@lucide/svelte'
  import { ACTIVE, eta, jobState } from '../lib/jobs.svelte'
  import { setCues, setTags, usb, usbSummary, type Stick, type UsbPreview, type UsbResult } from '../lib/usb.svelte'
  import ClubCheck from '../components/ClubCheck.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import Section from '../components/Section.svelte'
  import { finds } from '../lib/find'
  import { href } from '../lib/router.svelte'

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

  onMount(() => {
    // An export that already runs is shown again.
    jobId = jobState.jobs.find((j) => j.kind === 'usb_export' && ACTIVE.includes(j.status))?.id ?? null
    loadLists()
    findSticks()
    const timer = setInterval(findSticks, 2500) // a stick plugged in now just appears
    return () => clearInterval(timer)
  })

  function loadLists() {
    api.get<Playlist[]>('/api/playlists').then(
      (l) => ((lists = l), (error = null)),
      (e) => (error = errorText(e)),
    )
  }

  // The stick will hold exactly what is ticked, so what it already holds starts ticked:
  // nothing disappears from it by surprise.
  let seen = ''
  $effect(() => {
    if (!stick || !lists || seen === stick.id) return
    seen = stick.id
    const there = stick.playlists.flatMap((name) => {
      const same = lists!.filter((p) => p.name === name)
      return same.length === 1 ? [same[0].id] : []
    })
    usb.picked = [...new Set([...usb.picked, ...there])]
  })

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
    const body = { playlists: [...usb.picked], stick: stick?.path ?? null, leave_out: usb.leave }
    if (running) return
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
        params: { stick: stick.path, stick_id: stick.id, playlists: usb.picked, tags: usb.tags, cues: usb.cues, leave_out: usb.leave },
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
    ['Beat grids set by you', r.grids_hand ?? 0],
    ['Beat grids from Rekordbox', r.grids_rekordbox],
    ['Beat grids by Cratewise', r.grids_own],
  ]

  // The playlists, by name; what is ticked can be shown alone.
  let search = $state('')
  let onlyTicked = $state(false)
  const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare
  const listed = $derived(
    (lists ?? [])
      .filter((p) => finds(p.name, search) && (!onlyTicked || usb.picked.includes(p.id)))
      .toSorted((a, b) => byName(a.name, b.name)),
  )
  $effect(() => {
    if (!usb.picked.length) onlyTicked = false
  })
  function tickAll(items: Playlist[], on: boolean) {
    const ids = new Set(items.map((p) => p.id))
    usb.picked = on ? [...new Set([...usb.picked, ...ids])] : usb.picked.filter((id) => !ids.has(id))
  }

  const again = () => ((jobId = null), findSticks())

  const share = (n: number, s: Stick) => `${Math.min(100, (100 * n) / s.total_bytes)}%`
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

{#snippet choice(p: Playlist)}
  {@const owned = p.counts ? p.counts.owned + p.counts.owned_edit : 0}
  <label class={{ on: usb.picked.includes(p.id) }}>
    <input type="checkbox" disabled={running} checked={usb.picked.includes(p.id)} onchange={() => toggle(p.id)} />
    {#if p.covers?.length}<Mosaic ids={p.covers} size={36} radius="var(--radius-sm)" />{:else}<span class="blank"><ListMusic size={16} /></span>{/if}
    <span class="name">{p.name}</span>
    <span class="muted num">{p.source === 'own' && owned === p.track_count ? plural(owned, 'song') : `${count(owned)} of ${plural(p.track_count, 'song')}`}</span>
  </label>
{/snippet}

<!-- The stick itself: what is on it, what comes, and how far the export is. -->
{#snippet drawing(s: Stick | null, adds: number, fits: boolean)}
  <span class="drawing" aria-hidden="true">
    <span class="case">
      {#if s}<span class="used" style:width={share(s.total_bytes - s.free_bytes, s)}></span>{#if adds}<span class={['new', !fits && 'over']} style:width={share(adds, s)}></span>{/if}
      {:else}<span class="new" style:width="{adds}%"></span>{/if}
    </span><span class="plug"></span>
  </span>
{/snippet}

{#snippet group(id: string, title: string, items: Playlist[])}
  {@const n = items.filter((p) => usb.picked.includes(p.id)).length}
  <Section {id} {title} count={items.length} note={n ? `${count(n)} chosen` : null} force={!!search.trim() || onlyTicked}>
    {#snippet actions()}
      {#if items.length > 1}<button class="small" disabled={running} onclick={() => tickAll(items, n < items.length)}>{n < items.length ? 'Choose all' : 'Choose none'}</button>{/if}
    {/snippet}
    <div class="lists">{#each items as p (p.id)}{@render choice(p)}{/each}</div>
  </Section>
{/snippet}

<div class="page usb">
  <PageHeader title="USB stick" subtitle="Choose playlists, plug in a stick, export. For Pioneer players such as the XDJ-1000MK2, without Rekordbox." />

  {#if lists && !lists.length}
    <EmptyState icon={Usb} title="No playlists yet" text="Make a playlist of your own or import one, then put it on a stick here.">
      <a class="button primary" href={href('playlists')}>Go to Playlists</a>
    </EmptyState>
  {:else}
    <div class="sides">
      <section aria-label="Playlists">
        {#if !lists}<Loading {error} onretry={loadLists} rows={6} />{/if}
        {#if lists?.length}
          <div class="find">
            <input type="search" placeholder="Find a playlist…" aria-label="Find a playlist" bind:value={search} />
            <label class="muted"><input type="checkbox" bind:checked={onlyTicked} disabled={!usb.picked.length} /> Only chosen ({count(usb.picked.length)})</label>
          </div>
        {/if}
        {#if lists}
          {@const own = listed.filter((p) => p.source === 'own')}
          {@const rest = listed.filter((p) => p.source !== 'own')}
          {#if own.length}{@render group('usb.own', 'Your playlists', own)}
          {:else if !lists.some((p) => p.source === 'own')}
            <p class="muted">No playlists of your own yet. <a href={href('playlists')}>Make one on Playlists.</a></p>
          {/if}
          {#if rest.length}
            {@render group('usb.imported', 'Imported', rest)}
            <p class="muted small">Only the songs you own go on the stick.</p>
          {/if}
          {#if !listed.length}<p class="muted">No playlist is called that.</p>{/if}
        {/if}
      </section>

      <section class="card stay" aria-label="Stick">
        {#if running}
          <h2>Exporting…</h2>
          {@render drawing(null, pct, true)}
          <div class="sr-only" role="progressbar" aria-label="Export" aria-valuemin="0" aria-valuemax="100" aria-valuenow={Math.round(pct)}></div>
          <p class="sum">{#if job?.total}<b>{count(job.done)}</b> of {plural(job.total, 'song')} {eta(job)}{:else}Preparing…{/if}</p>
          <p class="now muted">{job?.message ?? ''}</p>
          <p class="muted">Keep the stick plugged in. You can leave this page and keep working.</p>
          <div class="go"><button class="big" onclick={cancel}>Stop</button></div>
        {:else if result}
          <h2 class="done"><CircleCheck size={26} /> Ready to play</h2>
          <p><strong>{result.stick}</strong>: {usbSummary(result)}</p>
          <dl class="facts">
            {#each facts(result) as [name, n] (name)}
              {#if n}<div><dt>{name}</dt><dd>{count(n)}</dd></div>{/if}
            {/each}
          </dl>
          {@render names(`${plural(result.without_grid.length, 'song')} without beat grid: quantize and sync won't work on them`, result.without_grid)}
          {@render names(`${plural(result.unplayable.length, 'song')} left out: the player can't play the format`, result.unplayable)}
          {@render names(`${plural(result.too_big.length, 'song')} left out: larger than 4 GB`, result.too_big)}
          {#if result.failed}
            <p class="tone-warn">{plural(result.failed, 'song')} couldn't be read. <a href="#/jobs">Activity</a> has the reasons.</p>
          {/if}
          <p>Eject the stick on this computer before you pull it out.</p>
          <div class="go"><button class="big" onclick={again}>Export again</button></div>
        {:else}
          {#if job}<p class="error" role="alert">{job.message ?? 'The export stopped.'}</p>{/if}
          {#if sticks === null}
            {#if !error}<p class="muted">Looking for USB sticks…</p>{/if}
          {:else if !sticks.length}
            <div class="none"><span class="drawing" aria-hidden="true"><span class="case"></span><span class="plug"></span></span><h2>Plug in a USB stick</h2><p>It appears here by itself.</p></div>
          {:else}
            <div class="sticks" role="radiogroup" aria-label="Stick">
              {#each sticks as s (s.path)}
                {@const on = chosen === s.path}
                <label class={['stick', { on, off: s.problem, alone: sticks.length === 1 }]}>
                  <input type="radio" name="stick" value={s.path} bind:group={chosen} disabled={!!s.problem} />
                  <span class="line">
                    <span class="name">{s.name}</span>
                    {#if !s.problem}<span class="free">{bytes(s.free_bytes)} free</span>{/if}
                  </span>
                  {#if s.problem}<span class="why">{s.problem}</span>
                  {:else}
                    {@render drawing(s, on ? (preview?.changes?.copy_bytes ?? 0) : 0, preview?.changes?.fits ?? true)}
                    <span class="muted where" title={s.path}>{s.name === s.path ? '' : `${s.path}, `}{s.made_by === 'cratewise' ? `has ${s.playlists.join(', ') || 'an unfinished export'}` : 'no playlists yet'}</span>
                  {/if}
                </label>
              {/each}
            </div>
          {/if}

          {#if preview}
            <p class="sum"><b>{plural(preview.tracks, 'song')}</b> from {plural(usb.picked.length, 'playlist')}</p>
            {#if stick && preview.changes}
              {@const c = preview.changes}
              <p class="muted">
                {#if c.copy_tracks}{count(c.copy_tracks)} to copy ({bytes(c.copy_bytes)}){:else}all files are already there{/if},
                {bytes(Math.max(0, stick.free_bytes - c.copy_bytes))} left after that{#if c.remove_tracks}, {count(c.remove_tracks)} no longer needed, removed from the stick{/if}.
                {#if stick.made_by === 'cratewise'}The stick will hold exactly the playlists chosen here.{/if}
              </p>
              {#if !c.fits}<p class="error">That doesn't fit. Choose fewer playlists or a bigger stick.</p>{/if}
            {/if}
          {/if}
          {#if error && lists}<p class="error" role="alert">{error}</p>{/if}
          <div class="go">
            <button class="primary big" disabled={!ready} onclick={start}><Usb size={18} /> {preview?.tracks ? `Export ${plural(preview.tracks, 'song')}` : 'Export'}</button>
            {#if !usb.picked.length}<span class="muted">Choose a playlist first.</span>{:else if !stick && sticks?.length}<span class="muted">Choose a stick first.</span>{/if}
          </div>
          <p class="muted small">Tried on an XDJ-1000MK2. Still, try every new stick before a gig.</p>

          {#if preview}
            {@render names(`${plural(preview.swapped.length, 'song')}: your best file won't play on this player (FLAC, ALAC), so another copy is used`, preview.swapped)}
            {@render names(`${plural(preview.left_out.length, 'song')} left out: the club check found something`, preview.left_out)}
            {@render names(`${plural(preview.unplayable.length, 'song')} left out: the player can't play the format`, preview.unplayable)}
            {@render names(`${plural(preview.without_bpm.length, 'song')} not analyzed yet: no beat grid`, preview.without_bpm)}
          {/if}
          {#if usb.picked.length}<ClubCheck playlists={usb.picked} leave={usb.leave} onleave={(v) => (usb.leave = v)} />{/if}
          <label class="tags">
            <input type="checkbox" checked={usb.cues} onchange={(e) => setCues(e.currentTarget.checked)} />
            <span>With cues <span class="muted small">Your hot cues A to H, loops and memory points.</span></span>
          </label>
          <label class="tags">
            <input type="checkbox" checked={usb.tags} onchange={(e) => setTags(e.currentTarget.checked)} />
            <span>With tags <span class="muted small">Genre, mood, time of day and set role. Wider genres count too: House also finds Deep House. On the player, open a list of songs and hold TRACK FILTER for over a second to choose. (TAG LIST is something else: songs you mark on the player itself.)</span></span>
          </label>
        {/if}
      </section>
    </div>
  {/if}
</div>

<style>
  .sides {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 480px);
    gap: var(--s-8);
    align-items: start;
  }
  .tags {
    display: flex;
    gap: var(--s-3);
    align-items: baseline;
    margin-top: var(--s-5);
  }
  .tags .muted {
    display: block;
  }
  h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-5);
  }
  /* The stick stays in view beside a long list of playlists. */
  .stay {
    position: sticky;
    top: 0;
    max-height: calc(100vh - 2 * var(--s-7));
    overflow: auto;
  }
  .find {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-bottom: var(--s-4);
  }
  .find input[type='search'] {
    flex: 1;
    min-width: 0;
  }
  .find label {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    white-space: nowrap;
  }
  .go {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-top: var(--s-6);
  }
  p {
    margin: var(--s-4) 0;
  }
  .none {
    display: grid;
    justify-items: center;
    gap: var(--s-3);
    padding: var(--s-7) 0;
    text-align: center;
    color: var(--muted);
  }
  .none p {
    margin: 0;
  }
  .none h2 {
    margin: var(--s-5) 0 0;
    font-size: var(--t-4);
    color: var(--text);
  }
  .sticks {
    display: grid;
    gap: var(--s-3);
  }
  .stick {
    display: grid;
    gap: var(--s-4);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    background: var(--surface-2);
    cursor: pointer;
  }
  .stick.on {
    background: var(--accent-row);
  }
  .stick.alone {
    padding: 0;
    background: none;
  }
  .stick:focus-within {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  .stick.off {
    padding: var(--s-5);
    background: var(--surface-2);
    cursor: default;
  }
  .stick input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
  }
  .where {
    overflow: hidden;
    font-size: var(--t-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .line {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--s-5);
  }
  .line .name {
    font-size: var(--t-4);
  }
  .name {
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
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
    display: grid;
    gap: var(--s-1);
  }
  .lists label {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    min-height: var(--row);
    padding: var(--s-2) var(--s-5) var(--s-2) var(--s-4);
    border-radius: var(--radius);
    cursor: pointer;
  }
  .lists label:hover {
    background: var(--surface);
  }
  .lists label.on {
    background: var(--accent-row);
  }
  .blank {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
    color: var(--muted);
  }
  .lists .name {
    flex: 1;
  }
  .drawing {
    display: flex;
    align-items: center;
    width: 100%;
  }
  .none .drawing {
    width: 220px;
  }
  .case {
    display: flex;
    flex: 1;
    height: 48px;
    padding: var(--s-2);
    border-radius: var(--radius-lg);
    background: var(--well);
    box-shadow: inset 0 0 0 1px var(--border-strong);
  }
  .used,
  .new {
    border-radius: var(--radius-sm);
  }
  .plug {
    width: 30px;
    height: 28px;
    border: 1px solid var(--border-strong);
    border-left: 0;
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  }
  .case .used {
    background: var(--surface-4);
  }
  .case .new {
    min-width: 4px;
    background: var(--accent);
    transition: width var(--slow) var(--ease);
  }
  .case .new.over {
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
  }
  .sum {
    margin: var(--s-6) 0 0;
    font-size: var(--t-4);
    color: var(--muted);
  }
  .sum b {
    font-size: var(--t-5);
    color: var(--text);
  }
  .sum + p {
    margin-top: var(--s-2);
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
    font-size: var(--t-4);
    font-variant-numeric: tabular-nums;
  }
</style>
