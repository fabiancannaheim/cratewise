<script lang="ts">
  import PageHeader from '../components/PageHeader.svelte'
  import { AudioWaveform, Files, Folder, RefreshCw, Sparkles, Star, Tags } from '@lucide/svelte'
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
  import { fromList, play, player } from '../lib/player.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import { quarantine, resolveGroups } from '../lib/quarantine.svelte'

  const PAGE = 50
  const KIND_LABELS: Record<string, string> = {
    exact: 'Exact copy',
    same_audio: 'Same audio',
    same_metadata: 'Same name',
  }
  const KIND_HELP: Record<string, string> = {
    exact: 'Byte-for-byte identical files.',
    same_audio: 'The audio fingerprints match: the same recording, maybe another format or tags.',
    same_metadata: "Same artist, title and mix and a similar length, but the audio couldn't confirm it. Listen first.",
  }

  let status = $state<'open' | 'ignored' | 'resolved'>('open')
  let kind = $state('')
  let groups = $state<DuplicateGroup[]>([])
  let total = $state(0)
  let summary = $state<DuplicateSummary | null>(null)
  let highConfidence = $state(0)
  let loading = $state(false)
  let cur = $state(0)
  let listEl: HTMLDivElement | undefined = $state()

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function load(append = false) {
    loading = true
    try {
      const params = { status, kind: kind || null, limit: PAGE, offset: append ? groups.length : 0 }
      const [page, sum, high] = await Promise.all([
        api.get<{ items: DuplicateGroup[]; total: number }>('/api/duplicates', params),
        api.get<DuplicateSummary>('/api/duplicates/summary'),
        api.get<{ total: number }>('/api/duplicates', { min_confidence: 0.95, limit: 1 }),
      ])
      groups = append ? [...groups, ...page.items] : page.items
      total = page.total
      summary = sum
      highConfidence = high.total
      if (!append) cur = 0
    } catch (e) {
      say(errorText(e), true)
    } finally {
      loading = false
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
      say(next === 'ignored' ? 'Marked as not duplicates. It stays hidden when duplicates are searched again.' : 'Back in the open list.')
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
      say('Searching for duplicates: see the status bar.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function focusGroup(i: number) {
    cur = Math.max(0, Math.min(groups.length - 1, i))
    await tick()
    listEl?.querySelector(`[data-index="${cur}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    if (cur >= groups.length - 3 && groups.length < total && !loading) load(true)
  }

  function keydown(e: KeyboardEvent) {
    if (quarantine.stage !== 'closed' || overlayOpen()) return
    const target = e.target as HTMLElement
    if (target.closest('input, select, textarea')) return
    // A focused button handles its own Enter/Space.
    if (target.closest('button, a') && (e.key === 'Enter' || e.key === ' ')) return
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const g = groups[cur]
    if (e.key === 'j' || e.key === 'ArrowDown') focusGroup(cur + 1)
    else if (e.key === 'k' || e.key === 'ArrowUp') focusGroup(cur - 1)
    else if (!g) return
    else if (/^[1-9]$/.test(e.key)) {
      const m = g.members[Number(e.key) - 1]
      if (m) setKeeper(g, m)
    } else if (e.key === 'Enter' && g.status === 'open') resolve(g)
    else if (e.key === 'n' && g.status === 'open') setStatus(g, 'ignored')
    else if (e.key === ' ') {
      const keeper = g.members.find((m) => m.id === g.keeper_track_id) ?? g.members[0]
      play(keeper, { list: fromList(g.members) })
    } else return
    e.preventDefault()
  }

  // ---- comparison card (UI_PLAN 4.6): copies side by side, only differences stand out

  const dirOf = (m: DuplicateMember) => {
    const rel = (m.rel_path ?? m.filename).replaceAll('\\', '/')
    const i = rel.lastIndexOf('/')
    return i < 0 ? '(music folder)' : rel.slice(0, i)
  }
  const tagCount = (m: DuplicateMember) =>
    [m.artist, m.title, m.mix, m.label, m.year].filter((v) => v !== null && v !== '').length

  type Row = { label: string; key: (m: DuplicateMember) => string | number | null; help?: string }
  const ROWS: Row[] = [
    { label: 'Track', key: (m) => `${m.artist ?? ''}|${m.title ?? ''}|${m.mix ?? ''}` },
    { label: 'Format', key: (m) => `${m.ext}|${m.bitrate_kbps}|${m.bitrate_mode}|${m.bit_depth}` },
    { label: 'Sound', key: (m) => `${m.quality_verdict}|${Math.round((m.cutoff_hz ?? 0) / 500)}`, help: 'Where the sound stops (cut-off): a hint of the source quality.' },
    { label: 'Length', key: (m) => Math.round(m.duration_s ?? 0) },
    { label: 'Size', key: (m) => m.size_bytes },
    { label: 'Tags', key: (m) => `${tagCount(m)}|${m.label ?? ''}|${m.year ?? ''}`, help: 'Tags filled in: artist, title, mix, label, year.' },
    { label: 'Cover', key: (m) => m.has_artwork ?? 0 },
    { label: 'BPM · key', key: (m) => `${Math.round(m.bpm ?? 0)}|${m.key_camelot ?? ''}` },
    { label: 'Folder', key: dirOf },
    { label: 'File name', key: (m) => m.filename },
  ]
  const same = (g: DuplicateGroup, r: Row) => new Set(g.members.map(r.key)).size <= 1
  const longest = (g: DuplicateGroup) => Math.max(1, ...g.members.map((m) => m.duration_s ?? 0))

  const reviewed = $derived(countOf('resolved') + countOf('ignored'))
  const allGroups = $derived(reviewed + openCount)
  const progress = $derived(allGroups ? reviewed / allGroups : 0)
</script>

<svelte:window onkeydown={keydown} />

<div class="page dupes">
  <PageHeader title="Duplicates" subtitle="The same song more than once: keep the best copy, quarantine the rest.">
    <button onclick={findAgain}><RefreshCw size={15} /> Search again</button>
  </PageHeader>

  {#if summary}
    <section class="card progress-card">
      <svg viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="{Math.round(progress * 100)} % reviewed">
        <circle class="ring-bg" cx="32" cy="32" r="26" />
        <circle class="ring" cx="32" cy="32" r="26" stroke-dasharray="{163.36 * progress} 163.36" transform="rotate(-90 32 32)" />
        <text x="32" y="36">{Math.round(progress * 100)}%</text>
      </svg>
      <div class="progress-text">
        <div class="big">
          <strong>{f.count(reviewed)}</strong> of {f.count(allGroups)} reviewed
          {#if summary.freed_bytes}<span class="muted"> · {f.bytes(summary.freed_bytes)} freed so far</span>{/if}
        </div>
        <div class="muted">
          {#if openCount}
            {f.count(openCount)} group{openCount === 1 ? '' : 's'} to go · {f.count(summary.extra_files)} extra
            file{summary.extra_files === 1 ? '' : 's'} · {f.bytes(summary.reclaimable_bytes)} can still be freed
          {:else}
            Nothing left to review.
          {/if}
        </div>
      </div>
      {#if status === 'open'}
        <div class="bulk">
          <button disabled={!summary?.counts.open.exact} onclick={() => resolveBulk({ kind: 'exact' })}
            >Resolve all exact copies ({f.count(summary?.counts.open.exact ?? 0)})</button
          >
          <button disabled={!highConfidence} onclick={() => resolveBulk({ min_confidence: 0.95 })}
            >Resolve all ≥ 95 % ({f.count(highConfidence)})</button
          >
        </div>
      {/if}
    </section>
  {/if}

  <div class="bar">
    <div class="tabs" role="tablist">
      {#each [['open', 'To review'], ['ignored', 'Not duplicates'], ['resolved', 'Resolved']] as [s, label] (s)}
        <button
          role="tab"
          aria-selected={status === s}
          class={{ active: status === s }}
          onclick={() => setFilter({ status: s as typeof status })}>{label} <span class="muted">{countOf(s as typeof status)}</span></button
        >
      {/each}
    </div>
    <select value={kind} onchange={(e) => setFilter({ kind: (e.target as HTMLSelectElement).value })} aria-label="Kind">
      <option value="">All kinds</option>
      {#each Object.entries(KIND_LABELS) as [k, label] (k)}<option value={k}>{label}</option>{/each}
    </select>
    <span class="spacer"></span>
    {#if status === 'open' && groups.length}
      <span class="muted small keys">
        <kbd>J</kbd>/<kbd>K</kbd> move · <kbd>1</kbd>–<kbd>9</kbd> keep · <kbd>Enter</kbd> resolve · <kbd>N</kbd> not
        duplicates · <kbd>Space</kbd> play
      </span>
    {/if}
  </div>

  <div class="list" bind:this={listEl}>
    {#each groups as g, i (g.id)}
      {@render card(g, i)}
    {:else}
      {#if !loading}
        {#if status === 'open'}
          <EmptyState
            icon={Sparkles}
            title="No duplicates to review"
            text={'Duplicates are searched after each analysis. New downloads? Run "Search again".'}
          />
        {:else}
          <EmptyState title="Nothing here" />
        {/if}
      {/if}
    {/each}
    {#if groups.length < total}
      <button disabled={loading} onclick={() => load(true)}>Show more ({f.count(total - groups.length)} left)</button>
    {/if}
  </div>
</div>

{#snippet card(g: DuplicateGroup, i: number)}
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <section class={['card group', { current: i === cur }]} data-index={i} onclick={() => (cur = i)}>
    <header>
      <span class="badge kind" title={KIND_HELP[g.kind]}>
        {#if g.kind === 'exact'}<Files size={13} />{:else if g.kind === 'same_audio'}<AudioWaveform size={13} />{:else}<Tags
            size={13}
          />{/if}
        {KIND_LABELS[g.kind] ?? g.kind}
      </span>
      {#if g.confidence !== null}<span class="muted small">{Math.round(g.confidence * 100)} % sure</span>{/if}
      {#if g.status === 'open' && g.reclaimable_bytes}<span class="muted small">· frees {f.bytes(g.reclaimable_bytes)}</span>{/if}
      <span class="spacer"></span>
      {#if g.status === 'open'}
        <button class="small link" onclick={() => focusGroup(i + 1)} title="Decide later (J)">Skip</button>
        <button class="small" onclick={() => setStatus(g, 'ignored')} title="These are different tracks (N)">Not duplicates</button>
        <button class="small primary" onclick={() => resolve(g)} title="Keep the starred file, move the others to quarantine (Enter)"
          >Resolve</button
        >
      {:else if g.status === 'ignored'}
        <button class="small" onclick={() => setStatus(g, 'open')}>They are duplicates after all</button>
      {:else}
        <a class="small" href="#/history">See History to undo</a>
      {/if}
    </header>

    <div class="compare" style:--n={g.members.length}>
      <div class="rowlabel head"></div>
      {#each g.members as m, k (m.id)}
        {@render copyHead(g, m, k, i, m.id === g.keeper_track_id)}
      {/each}

      {#each ROWS as r (r.label)}
        {@render row(g, r, same(g, r))}
      {/each}
    </div>
  </section>
{/snippet}

{#snippet copyHead(g: DuplicateGroup, m: DuplicateMember, k: number, i: number, keeper: boolean)}
        <div class={['copy head', { keeper, gone: m.status !== 'present' }]}>
          <div class="copy-top">
            <Artwork trackId={m.id} size={44} seed={m.artist ?? m.filename} radius="6px" />
            <div class="copy-actions">
              <button
                class={['keep', { on: keeper }]}
                disabled={g.status !== 'open'}
                onclick={(e) => (e.stopPropagation(), setKeeper(g, m))}
                title={keeper ? (g.keeper_source === 'user' ? 'Your choice to keep' : 'Suggested to keep') : `Keep this one instead (${k + 1})`}
              >
                <Star size={14} fill={keeper ? 'currentColor' : 'none'} />
                {keeper ? 'Keep' : `Keep ${k < 9 ? k + 1 : ''}`}
              </button>
              <button
                class={['icon', 'play', { playing: player.track?.id === m.id && player.playing }]}
                onclick={(e) => (e.stopPropagation(), play(m, { list: fromList(g.members) }))}
                title="Listen"
                aria-label="Listen"><PlayIcon playing={player.track?.id === m.id && player.playing} size={14} /></button
              >
            </div>
          </div>
          <div class="wave" style:width="{(100 * (m.duration_s ?? 0)) / longest(g)}%">
            {#if i === cur && m.status === 'present'}
              <Waveform trackId={m.id} duration={m.duration_s ?? 0} height={26} />
            {:else}
              <div class="wave-placeholder"></div>
            {/if}
          </div>
          {#if keeper && m.reasons.some((r) => r.points > 0)}
            <div class="why">{m.reasons.filter((r) => r.points > 0).map((r) => r.text).join(' · ')}</div>
          {/if}
        </div>
{/snippet}

{#snippet row(g: DuplicateGroup, r: Row, eq: boolean)}
  <div class={['rowlabel', { eq }]} title={r.help}>{r.label}</div>
  {#each g.members as m (m.id)}
    <div class={['cell', { eq, keeper: m.id === g.keeper_track_id, gone: m.status !== 'present' }]}>
      {@render value(r.label, m)}
    </div>
  {/each}
{/snippet}

{#snippet value(label: string, m: DuplicateMember)}
  {#if label === 'Track'}
    <span class="ellipsis" title="{m.artist ?? '?'} – {m.title ?? m.filename}{m.mix ? ` (${m.mix})` : ''}"
      >{m.artist ?? '?'} – {m.title ?? m.filename}{#if m.mix}{' '}<span class="muted">({m.mix})</span>{/if}</span
    >
  {:else if label === 'Format'}
    <FormatBadge ext={m.ext} lossless={m.is_lossless} />
    <span class="num">{f.bitrate(m)}</span>
  {:else if label === 'Sound'}
    <QualityIcon verdict={m.quality_verdict} label />
    {#if m.cutoff_hz}<span class="muted num"> · {(m.cutoff_hz / 1000).toFixed(1)} kHz</span>{/if}
  {:else if label === 'Length'}
    <span class="num">{f.duration(m.duration_s)}</span>
  {:else if label === 'Size'}
    <span class="num">{f.bytes(m.size_bytes)}</span>
  {:else if label === 'Tags'}
    <span class="num">{tagCount(m)}/5</span>
    {#if m.label || m.year}<span class="muted"> · {[m.label, m.year].filter(Boolean).join(' · ')}</span>{/if}
  {:else if label === 'Cover'}
    {m.has_artwork ? 'Yes' : 'No'}
  {:else if label === 'BPM · key'}
    <span class="num">{f.bpm(m.bpm)}</span>
    <KeyChip code={m.key_camelot} size="sm" />
  {:else if label === 'Folder'}
    <span class="ellipsis folder" title={m.path}><Folder size={13} /> {dirOf(m)}</span>
  {:else}
    <span class="ellipsis mono" title={m.path}>{m.filename}</span>
  {/if}
{/snippet}

<style>
  .dupes {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .progress-card {
    display: flex;
    align-items: center;
    gap: 1rem;
    padding: 0.8rem 1.1rem;
    margin-bottom: 0.9rem;
    flex-wrap: wrap;
  }
  .ring-bg {
    fill: none;
    stroke: var(--surface-3);
    stroke-width: 7;
  }
  .ring {
    fill: none;
    stroke: var(--accent);
    stroke-width: 7;
    stroke-linecap: round;
    transition: stroke-dasharray 0.6s var(--ease);
  }
  .progress-card text {
    fill: var(--text);
    font-size: 14px;
    font-weight: 680;
    text-anchor: middle;
  }
  .progress-text {
    flex: 1;
    min-width: 260px;
  }
  .progress-text .big {
    font-size: 1.05rem;
  }
  .bulk {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.6rem;
    flex-wrap: wrap;
  }
  .spacer {
    flex: 1;
  }
  .tabs {
    display: flex;
    gap: 0.25rem;
  }
  .tabs button.active {
    border-color: var(--accent);
    color: var(--accent);
  }
  .small {
    font-size: 0.85rem;
  }
  .list {
    overflow: auto;
    flex: 1;
    min-height: 0;
    padding-bottom: 2rem;
  }
  .group {
    margin-bottom: 0.75rem;
    padding: 0.75rem 0.9rem 0.6rem;
    transition: border-color var(--fast) var(--ease), box-shadow var(--fast) var(--ease);
  }
  .group.current {
    border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
    box-shadow: var(--shadow);
  }
  header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.6rem;
  }
  .kind {
    color: var(--text);
  }
  .compare {
    display: grid;
    grid-template-columns: 7rem repeat(var(--n), minmax(190px, 1fr));
    overflow-x: auto;
    font-size: 0.88rem;
  }
  .compare > div {
    padding: 0.28rem 0.6rem;
    border-top: 1px solid var(--border);
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .compare > .head {
    border-top: none;
    flex-direction: column;
    align-items: stretch;
    padding-bottom: 0.5rem;
  }
  .rowlabel {
    color: var(--muted);
    font-size: 0.8rem;
  }
  /* equal for every copy: nothing to decide here */
  .rowlabel.eq,
  .cell.eq {
    color: var(--faint);
  }
  .cell:not(.eq) {
    font-weight: 560;
  }
  .copy.keeper,
  .cell.keeper {
    background: color-mix(in srgb, var(--accent) 8%, transparent);
  }
  .copy.keeper {
    border-radius: var(--radius) var(--radius) 0 0;
    box-shadow: inset 0 2px 0 var(--accent);
  }
  .gone {
    opacity: 0.5;
  }
  .copy-top {
    display: flex;
    align-items: center;
    gap: 0.6rem;
  }
  .copy-actions {
    display: flex;
    align-items: center;
    gap: 0.3rem;
  }
  .keep {
    padding: 0.15rem 0.55rem;
    font-size: 0.82rem;
    color: var(--muted);
  }
  .keep.on {
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 50%, transparent);
    background: var(--accent-soft);
  }
  .keep:disabled {
    opacity: 1;
  }
  .play.playing {
    color: var(--accent);
  }
  .wave {
    margin-top: 0.4rem;
    min-width: 30px;
  }
  .wave-placeholder {
    height: 26px;
    border-radius: 3px;
    background: linear-gradient(90deg, var(--surface-3), var(--surface-2));
    opacity: 0.6;
  }
  .why {
    font-size: 0.76rem;
    color: var(--accent);
    margin-top: 0.3rem;
    line-height: 1.3;
  }
  .ellipsis {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
    display: block;
  }
  .compare > .head {
    display: flex;
    white-space: normal;
  }
  .folder :global(svg) {
    vertical-align: -2px;
  }
  .mono {
    font-size: 0.8rem;
  }
</style>
