<script lang="ts">
  // The same song more than once (UI_PLAN U11): the waiting songs on the left, one of them
  // large beside it. Each copy says what is different about it; the one to keep stands out.
  import Splitter from '../components/Splitter.svelte'
  import { paneWidth } from '../lib/panes.svelte'
  import Dialog from '../components/Dialog.svelte'
  import Proof from '../components/Proof.svelte'
  import Select from '../components/Select.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import Popover from '../components/Popover.svelte'
  import { Archive, AudioLines, Check, Folder, Layers, RefreshCw, Sparkles } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import Artwork from '../components/Artwork.svelte'
  import FormatBadge from '../components/FormatBadge.svelte'
  import KeyChip from '../components/KeyChip.svelte'
  import QualityIcon from '../components/QualityIcon.svelte'
  import Waveform from '../components/Waveform.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount, tick } from 'svelte'
  import { api, errorText, type DuplicateGroup, type DuplicateMember, type DuplicateSummary } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { overlayOpen } from '../lib/ui.svelte'
  import { currentTime, fromList, play, player, seek } from '../lib/player.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import { quarantine, resolveGroups } from '../lib/quarantine.svelte'

  const PAGE = 50
  let proving = $state<DuplicateGroup | null>(null)
  const KIND_LABELS: Record<string, string> = { exact: 'Exact copies', same_audio: 'Same recording', same_metadata: 'Same name' }
  const why = (g: DuplicateGroup) => {
    const sure = g.confidence === null ? '' : `, ${Math.round(g.confidence * 100)} % sure`
    if (g.kind === 'exact') return 'These files are identical, byte for byte.'
    if (g.kind === 'same_audio') return `The same recording${sure}: their sound matches.`
    return `The same name and about the same length${sure}. The sound couldn’t confirm it, so listen first.`
  }

  let status = $state<'open' | 'ignored' | 'resolved'>('open')
  let kind = $state('')
  let groups = $state<DuplicateGroup[]>([])
  let total = $state(0)
  let summary = $state<DuplicateSummary | null>(null)
  let highConfidence = $state(0)
  let loading = $state(false)
  let failed = $state<string | null>(null)
  let known = $state(false) // the first answer is there
  let cur = $state(0)
  let listEl: HTMLElement | undefined = $state()
  let back = $state(false) // which way the next one slides in
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  const g = $derived(groups[cur])

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  let ticket = 0
  async function load(append = false) {
    const mine = ++ticket
    loading = true
    try {
      const params = { status, kind: kind || null, limit: PAGE, offset: append ? groups.length : 0 }
      const [page, sum, high] = await Promise.all([
        api.get<{ items: DuplicateGroup[]; total: number }>('/api/duplicates', params),
        api.get<DuplicateSummary>('/api/duplicates/summary'),
        api.get<{ total: number }>('/api/duplicates', { min_confidence: 0.95, limit: 1 }),
      ])
      if (mine !== ticket) return // asked again meanwhile
      groups = append ? [...groups, ...page.items] : page.items
      total = page.total
      summary = sum
      highConfidence = high.total
      if (!append) cur = 0
      failed = null
      known = true
    } catch (e) {
      if (mine !== ticket) return
      if (append) say(errorText(e), true)
      else failed = errorText(e)
    } finally {
      if (mine === ticket) loading = false
    }
  }

  onMount(() => {
    load()
    return whenJobFinishes((job) => {
      if (['find_duplicates', 'analyze', 'apply_actions', 'undo_actions'].includes(job.kind)) load()
    })
  })

  function setFilter(next: { status?: typeof status; kind?: string }) {
    if (next.status) status = next.status
    if (next.kind !== undefined) kind = next.kind
    load()
  }

  const openCount = $derived(summary ? Object.values(summary.counts.open).reduce((a, b) => a + b, 0) : 0)
  const countOf = (s: 'open' | 'ignored' | 'resolved') =>
    summary ? Object.values(summary.counts[s]).reduce((a, b) => a + b, 0) : 0

  async function setKeeper(g: DuplicateGroup, m: DuplicateMember) {
    if (g.status !== 'open' || g.keeper_track_id === m.id) return
    try {
      await api.put(`/api/duplicates/${g.id}/keeper`, { track_id: m.id })
      g.keeper_track_id = m.id
      g.keeper_source = 'user'
      g.reclaimable_bytes = g.members
        .filter((x) => x.id !== m.id && x.status === 'present')
        .reduce((s, x) => s + (x.size_bytes ?? 0), 0)
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function removeGroup(g: DuplicateGroup) {
    const i = groups.indexOf(g)
    groups = groups.filter((x) => x !== g)
    total = Math.max(0, total - 1)
    cur = Math.min(Math.max(0, i), groups.length - 1)
    if (groups.length < 10 && groups.length < total) load(true)
  }

  async function setStatus(g: DuplicateGroup, next: 'open' | 'ignored') {
    try {
      await api.put(`/api/duplicates/${g.id}/status`, { status: next })
      removeGroup(g)
      const undo = async () => {
        try {
          await api.put(`/api/duplicates/${g.id}/status`, { status: next === 'open' ? 'ignored' : 'open' })
          await load()
          const i = groups.findIndex((x) => x.id === g.id)
          if (i >= 0) focusGroup(i)
        } catch (e) {
          say(errorText(e), true)
        }
      }
      toast(next === 'ignored' ? 'Kept both: not duplicates.' : 'Back in the list to review.', { action: { label: 'Undo', run: undo } })
      api.get<DuplicateSummary>('/api/duplicates/summary').then((s) => (summary = s))
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function resolve(g: DuplicateGroup) {
    resolveGroups({ group_ids: [g.id] }, () => removeGroup(g))
  }

  function resolveBulk(body: { kind?: string; min_confidence?: number }) {
    resolveGroups(body, () => load())
  }

  async function findAgain() {
    try {
      await api.post('/api/jobs', { kind: 'find_duplicates' })
      say('Searching for duplicates: progress is shown on the left.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function focusGroup(i: number) {
    const to = Math.max(0, Math.min(groups.length - 1, i))
    back = to < cur
    cur = to
    await tick()
    const entry = listEl?.querySelector<HTMLElement>(`[data-index="${cur}"]`)
    if (listEl?.contains(document.activeElement)) entry?.focus({ preventScroll: true })
    entry?.scrollIntoView({ block: 'nearest', behavior: calm ? 'auto' : 'smooth' })
    if (cur >= groups.length - 3 && groups.length < total && !loading) load(true)
  }

  function keydown(e: KeyboardEvent) {
    if (quarantine.stage !== 'closed' || overlayOpen() || proving) return
    const target = e.target as HTMLElement
    if (target.closest('input, select, textarea')) return
    // A focused button handles its own Enter/Space. The open group's entry in the list has nothing to do itself.
    if (target.closest('button:not([aria-current]), a') && (e.key === 'Enter' || e.key === ' ')) return
    if (e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === 'j' || e.key === 'ArrowDown') focusGroup(cur + 1)
    else if (e.key === 'k' || e.key === 'ArrowUp') focusGroup(cur - 1)
    else if (!g) return
    else if (/^[1-9]$/.test(e.key)) {
      const m = g.members[Number(e.key) - 1]
      if (m) setKeeper(g, m)
    } else if (e.key === 'Enter' && g.status === 'open') resolve(g)
    else if (e.key === 'h') proving = g
    else if (e.key === 'n' && g.status === 'open') setStatus(g, 'ignored')
    else if (e.key === ' ') {
      const now = g.members.find((m) => m.id === player.track?.id)
      play(now ?? keeperOf(g), { list: fromList(g.members) })
    } else return
    e.preventDefault()
  }

  // ---- the copies: only what differs is shown

  const keeperOf = (g: DuplicateGroup) => g.members.find((m) => m.id === g.keeper_track_id) ?? g.members[0]
  const dirOf = (m: DuplicateMember) => {
    const rel = (m.rel_path ?? m.filename).replaceAll('\\', '/')
    const i = rel.lastIndexOf('/')
    return i < 0 ? '(music folder)' : rel.slice(0, i)
  }
  const tagCount = (m: DuplicateMember) =>
    [m.artist, m.title, m.mix, m.label, m.year].filter((v) => v !== null && v !== '').length

  /** `worth`: higher is better, so the better copy can be marked. */
  type Row = { label: string; key: (m: DuplicateMember) => string | number | null; worth?: (m: DuplicateMember) => number; help?: string }
  const NAMES: Row = { label: 'Name', key: (m) => `${m.artist ?? ''}|${m.title ?? ''}|${m.mix ?? ''}` }
  const ROWS: Row[] = [
    { label: 'Format', key: (m) => `${m.ext}|${m.bitrate_kbps}|${m.bitrate_mode}|${m.bit_depth}` },
    { label: 'Sound', key: (m) => `${m.quality_verdict}|${Math.round((m.cutoff_hz ?? 0) / 500)}`, worth: (m) => (m.quality_verdict === 'ok' ? 100_000 : 0) + Math.round((m.cutoff_hz ?? 0) / 500), help: 'Where the sound stops: a hint of the source quality.' },
    { label: 'Length', key: (m) => Math.round(m.duration_s ?? 0) },
    { label: 'Size', key: (m) => m.size_bytes },
    { label: 'Tags', key: (m) => `${tagCount(m)}|${m.label ?? ''}|${m.year ?? ''}`, worth: tagCount, help: 'Filled in: artist, title, mix, label, year.' },
    { label: 'Cover', key: (m) => m.has_artwork ?? 0, worth: (m) => m.has_artwork ?? 0 },
    { label: 'BPM, key', key: (m) => `${Math.round(m.bpm ?? 0)}|${m.key_camelot ?? ''}` },
    { label: 'Folder', key: dirOf },
    { label: 'File', key: (m) => m.filename },
  ]
  const same = (g: DuplicateGroup, r: Row) => new Set(g.members.map(r.key)).size <= 1
  const best = (g: DuplicateGroup, r: Row, m: DuplicateMember) => !!r.worth && r.worth(m) === Math.max(...g.members.map(r.worth))
  const longest = (g: DuplicateGroup) => Math.max(1, ...g.members.map((m) => m.duration_s ?? 0))
  const rate = (m: DuplicateMember) => (/^\d+$/.test(f.bitrate(m)) ? `${f.bitrate(m)} kbps` : f.bitrate(m))
  const nameOf = (m: DuplicateMember) => m.title ?? m.filename
  const at = (g: DuplicateGroup) => g.members.indexOf(keeperOf(g)) + 1

  const reviewed = $derived(countOf('resolved') + countOf('ignored'))
  const allGroups = $derived(reviewed + openCount)
  const progress = $derived(allGroups ? reviewed / allGroups : 0)
</script>

<svelte:window onkeydown={keydown} />

<div class="page dupes">
  <PageHeader title="Duplicates" subtitle="The same song more than once. Keep the best copy, the others move to quarantine.">
    {#if status === 'open' && openCount}
      <Popover label="Settle many at once" align="right">
        {#snippet face()}<Layers size={16} /> Settle many at once{/snippet}
        {#snippet children(close)}
          <div class="bulk">
            <p>Keeps the suggested copy of each song. You see the list before anything moves.</p>
            <button disabled={!summary?.counts.open.exact} onclick={() => (close(), resolveBulk({ kind: 'exact' }))}>All exact copies <span class="num">{f.count(summary?.counts.open.exact ?? 0)}</span></button>
            <button disabled={!highConfidence} onclick={() => (close(), resolveBulk({ min_confidence: 0.95 }))}>All that are at least 95 % sure <span class="num">{f.count(highConfidence)}</span></button>
          </div>
        {/snippet}
      </Popover>
    {/if}
    <button onclick={findAgain}><RefreshCw size={16} /> Search again</button>
  </PageHeader>

  {#if failed || !known}
    <Loading error={failed} onretry={() => load()} rows={8} />
  {:else}
  <div class="desk" style:--list={paneWidth('copies', 'clamp(260px, 25vw, 360px)', 220, 620)}>
    <section class="queue" aria-label="Songs">
      <div class="sum">
        <p>
          {#if openCount}<strong>{f.count(openCount)}</strong> to go{#if summary?.reclaimable_bytes}, <strong>{f.bytes(summary.reclaimable_bytes)}</strong> to free{/if}{:else}All {f.count(allGroups)} looked at{/if}{#if summary?.freed_bytes}<br /><span class="muted">{f.bytes(summary.freed_bytes)} freed so far</span>{/if}
        </p>
        <div class="meter" role="img" aria-label="{Math.round(progress * 100)} % reviewed"><i style:width="{100 * progress}%"></i></div>
      </div>
      <div class="pick">
        <Select
          label="Show"
          value={status}
          options={([['open', 'To review'], ['ignored', 'Not duplicates'], ['resolved', 'Settled']] as const).map(([value, label]) => ({ value, label: `${label} (${f.count(countOf(value))})` }))}
          onchange={(v) => setFilter({ status: v as typeof status })}
        />
        <Select
          label="Kind"
          value={kind}
          options={[{ value: '', label: 'All kinds' }, ...Object.entries(KIND_LABELS).map(([k, label]) => ({ value: k, label }))]}
          onchange={(v) => setFilter({ kind: v })}
        />
      </div>
      <div class="list" bind:this={listEl}>
        {#each groups as x, i (x.id)}
          {@const m = keeperOf(x)}
          <button class={['one', { on: i === cur }]} data-index={i} aria-current={i === cur ? 'true' : undefined} onclick={() => focusGroup(i)}>
            <Artwork trackId={m.id} size={44} seed={m.artist ?? m.filename} radius="var(--radius-sm)" />
            <span class="who"><b class="clip">{nameOf(m)}{#if m.mix}{' '}<i>{m.mix}</i>{/if}</b><span class="clip">{m.artist ?? 'Unknown artist'}</span></span>
            <span class="num">{x.members.length} copies</span>
          </button>
        {/each}
        {#if groups.length < total}
          <button disabled={loading} onclick={() => load(true)}>Show more ({f.count(total - groups.length)} left)</button>
        {/if}
      </div>
    </section>
    <Splitter name="copies" label="Width of the list of songs" sizes="before" min={220} rest={620} />

    {#if g}
      {#key g.id}
        <section class="stage" aria-label="{nameOf(keeperOf(g))}: {g.members.length} copies" in:fly={{ x: back ? -32 : 32, duration: calm ? 0 : 180 }}>
          <header>
            <h2>{nameOf(keeperOf(g))}{#if keeperOf(g).mix}{' '}<span>{keeperOf(g).mix}</span>{/if}</h2>
            <p class="artist">{keeperOf(g).artist ?? 'Unknown artist'}</p>
            <div class="why">
              <p class="muted">{why(g)}</p>
              {#if g.members.some((m) => m.status === 'present')}
                <button onclick={() => (proving = g)} title="The same 20 seconds of each copy, also only the highs"><AudioLines size={16} /> Hear the difference <kbd>H</kbd></button>
              {/if}
            </div>
          </header>

          <div class="copies">
            {#each g.members as m, k (m.id)}{@render copy(g, m, k)}{/each}
          </div>

          <dl class="equal">
            <dt>The same in {g.members.length === 2 ? 'both' : 'all'}</dt>
            {#each ROWS.filter((r) => same(g, r)) as r (r.label)}
              <dd title={r.help}><span class="muted">{r.label}</span> {@render value(r.label, g.members[0])}</dd>
            {/each}
          </dl>

          <div class="acts">
            {#if g.status === 'open'}
              <button class="primary big" onclick={() => resolve(g)}><Archive size={18} /> Keep copy {at(g)}, quarantine {g.members.length === 2 ? 'the other' : `the other ${g.members.length - 1}`} <kbd>Enter</kbd></button>
              <button class="big" onclick={() => setStatus(g, 'ignored')}>Not duplicates <kbd>N</kbd></button>
            {:else if g.status === 'ignored'}
              <button class="primary big" onclick={() => setStatus(g, 'open')}>They are duplicates after all</button>
            {:else}
              <a class="button big" href="#/history">Undo it in History</a>
            {/if}
            {#if g.status === 'open' && groups.length > 1}<button class="big ghost" onclick={() => focusGroup(cur + 1 < groups.length ? cur + 1 : 0)}>Later <kbd>J</kbd></button>{/if}
          </div>
        </section>
      {/key}
    {:else}
      <div class="stage">
        {#if status === 'open'}
          <EmptyState
            icon={Sparkles}
            title={reviewed ? 'All duplicates are settled' : 'No duplicates to review'}
            text={reviewed && summary?.freed_bytes ? `You freed ${f.bytes(summary.freed_bytes)}. New copies show up here after the next analysis.` : 'Duplicates are searched after each analysis. New downloads? Run “Search again”.'}
          />
        {:else}
          <EmptyState title="Nothing here" />
        {/if}
      </div>
    {/if}
  </div>
  {/if}
</div>

{#if proving}
  <Dialog title="Hear the difference" width="40rem" onclose={() => (proving = null)}>
    <Proof
      copies={proving.members
        .filter((m) => m.status === 'present')
        .map((m) => ({ id: m.id, name: `${m.id === proving?.keeper_track_id ? 'Keep: ' : ''}${(m.ext ?? '').toUpperCase()} ${f.bitrate(m)}, ${m.filename}` }))}
    />
    {#snippet buttons()}<button onclick={() => (proving = null)}>Close</button>{/snippet}
  </Dialog>
{/if}

{#snippet copy(g: DuplicateGroup, m: DuplicateMember, k: number)}
  {@const keep = m.id === g.keeper_track_id}
  {@const here = player.track?.id === m.id}
  <article class={['copy', { keep, gone: m.status !== 'present' }]} aria-label="Copy {k + 1}{keep ? ', to keep' : ''}">
    <div class="mark">
      {#if keep}<span class="tag"><Check size={16} strokeWidth={2.6} /> Keep</span>
      {:else}<span class="muted">{g.status === 'resolved' ? 'Moved away' : g.status === 'ignored' ? 'Stays' : 'To quarantine'}</span>{/if}
      <span class="muted">Copy {k + 1}</span>
    </div>
    <div class="face">
      <button class="pic" onclick={() => play(m, { list: fromList(g.members) })} disabled={m.status !== 'present'} aria-label="{here && player.playing ? 'Pause' : 'Listen to'} copy {k + 1}">
        <Artwork trackId={m.id} size={76} seed={m.artist ?? m.filename} radius="var(--radius)" />
        <span class={['disc', { on: here && player.playing }]}><PlayIcon playing={here && player.playing} size={20} /></span>
      </button>
      <div class="fmt"><strong>{(m.ext ?? '?').toUpperCase()}</strong><span>{rate(m)}</span></div>
    </div>
    <div class="wave" style:width="{(100 * (m.duration_s ?? 0)) / longest(g)}%">
      {#if m.status === 'present'}
        <Waveform trackId={m.id} duration={m.duration_s ?? 0} position={here ? player.time : null} getPosition={currentTime} animate={here && player.playing} height={48}
          onseek={(s) => (here ? seek(s) : play(m, { startAt: s, list: fromList(g.members) }))} />
      {/if}
    </div>
    <dl>
      {#each [NAMES, ...ROWS.slice(1)].filter((r) => !same(g, r)) as r (r.label)}
        <dt title={r.help}>{r.label}</dt>
        <dd class={{ best: best(g, r, m), less: r.worth && !best(g, r, m) }}>{@render value(r.label, m)}</dd>
      {/each}
    </dl>
    {#if keep}
      {@const reasons = m.reasons.filter((r) => r.points > 0)}
      {#if g.keeper_source === 'user'}<p class="reason">Your choice.</p>
      {:else if reasons.length}<p class="reason">Suggested: {reasons.map((r) => r.text).join(', ')}.</p>{/if}
    {:else if g.status === 'open'}
      <button class="choose" onclick={() => setKeeper(g, m)}>Keep this one instead <kbd>{k + 1}</kbd></button>
    {/if}
  </article>
{/snippet}

{#snippet value(label: string, m: DuplicateMember)}
  {#if label === 'Name'}{m.artist ?? '?'} – {nameOf(m)}{m.mix ? ` (${m.mix})` : ''}
  {:else if label === 'Format'}<FormatBadge ext={m.ext} lossless={m.is_lossless} /> <span class="num">{rate(m)}</span>
  {:else if label === 'Sound'}<QualityIcon verdict={m.quality_verdict} label />{#if m.cutoff_hz}{' '}<span class="num">up to {(m.cutoff_hz / 1000).toFixed(1)} kHz</span>{/if}
  {:else if label === 'Length'}<span class="num">{f.duration(m.duration_s)}</span>
  {:else if label === 'Size'}<span class="num">{f.bytes(m.size_bytes)}</span>
  {:else if label === 'Tags'}<span class="num">{tagCount(m)} of 5</span>{#if m.label || m.year}, {[m.label, m.year].filter(Boolean).join(', ')}{/if}
  {:else if label === 'Cover'}{m.has_artwork ? 'Yes' : 'No'}
  {:else if label === 'BPM, key'}<span class="num">{f.bpm(m.bpm)}</span> <KeyChip code={m.key_camelot} size="sm" />
  {:else if label === 'Folder'}<span class="folder" title={m.path}><Folder size={15} /> {dirOf(m)}</span>
  {:else}<span title={m.path}>{m.filename}</span>{/if}
{/snippet}

<style>
  .dupes {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  p {
    margin: 0;
  }
  .desk {
    flex: 1;
    display: grid;
    grid-template-columns: var(--list) 1px minmax(0, 1fr);
    gap: var(--s-6);
    min-height: 0;
  }
  .queue {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    min-height: 0;
  }
  .meter {
    height: 6px;
    margin-top: var(--s-4);
    border-radius: var(--radius-sm);
    background: var(--chart-rest);
  }
  .meter i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--ok-fill);
    transition: width var(--slow) var(--ease);
  }
  .pick {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .list {
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding-bottom: var(--s-7);
  }
  .one {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: var(--s-5);
    width: 100%;
    min-height: 60px;
    padding: var(--s-3) var(--s-4);
    background: none;
    border-radius: var(--radius);
    font-weight: 400;
    text-align: left;
    color: var(--muted);
    content-visibility: auto;
    contain-intrinsic-height: 60px;
  }
  .one:hover:not(:disabled) {
    background: var(--surface-2);
  }
  .one.on {
    background: var(--accent-row);
    color: var(--text);
  }
  .who {
    display: grid;
    min-width: 0;
  }
  .who b {
    font-weight: 600;
    color: var(--text);
  }
  .who i {
    font-style: normal;
    font-weight: 400;
    color: var(--muted);
  }
  .one .num {
    font-size: var(--t-2);
  }
  .stage {
    display: flex;
    flex-direction: column;
    gap: var(--s-7);
    min-width: 0;
    min-height: 0;
    overflow: auto;
    padding: var(--s-1) var(--s-1) var(--s-7);
  }
  .stage > * {
    flex: none;
  }
  h2 {
    margin: 0;
    font-size: var(--t-6);
    line-height: 1.15;
    overflow-wrap: anywhere;
  }
  h2 span {
    font-weight: 400;
    color: var(--muted);
  }
  .artist {
    margin: var(--s-2) 0 var(--s-4);
    font-size: var(--t-4);
    color: var(--muted);
  }
  .why {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-4) var(--s-6);
  }
  .copies {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(270px, 1fr));
    gap: var(--s-6);
  }
  .copy {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    min-width: 0;
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .copy.keep {
    background: var(--surface-2);
    box-shadow: 0 0 0 2px var(--accent);
  }
  .copy.gone {
    opacity: 0.6;
  }
  .mark {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 28px;
  }
  .tag {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    padding: var(--s-2) var(--s-4);
    border-radius: var(--radius);
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 700;
  }
  .face {
    display: flex;
    align-items: center;
    gap: var(--s-6);
  }
  .pic {
    position: relative;
    height: auto;
    padding: 0;
    background: none;
  }
  .disc {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    width: 40px;
    height: 40px;
    margin: auto;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0.9;
  }
  .fmt {
    display: grid;
  }
  .fmt strong {
    font-size: var(--t-5);
    line-height: 1.15;
  }
  .fmt span {
    color: var(--muted);
  }
  .wave {
    min-width: 30px;
  }
  dl {
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    gap: var(--s-4) var(--s-6);
    margin: 0;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .best {
    font-weight: 600;
  }
  .less {
    color: var(--muted);
  }
  .folder :global(svg) {
    vertical-align: -2px;
  }
  .reason,
  .choose {
    margin-top: auto;
  }
  .reason {
    color: var(--muted);
    font-size: var(--t-2);
  }
  .equal {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3) var(--s-7);
    font-size: var(--t-2);
  }
  .acts {
    position: sticky;
    bottom: calc(var(--s-7) * -1);
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    padding: var(--s-5) 0;
    background: var(--bg);
  }
  .bulk {
    display: grid;
    gap: var(--s-4);
    width: 320px;
  }
  .bulk p {
    color: var(--muted);
  }
  .bulk button {
    justify-content: space-between;
  }
</style>
