<script lang="ts">
  import PageHeader from '../components/PageHeader.svelte'
  import { RefreshCw, Sparkles } from '@lucide/svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount, tick } from 'svelte'
  import { api, errorText, type DuplicateGroup, type DuplicateMember, type DuplicateSummary } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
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
    if (quarantine.stage !== 'closed') return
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

  function quality(m: DuplicateMember): string {
    const cutoff = m.cutoff_hz ? `${(m.cutoff_hz / 1000).toFixed(1)} kHz` : m.is_lossless ? 'full range' : ''
    return cutoff
  }

  function tagCount(m: DuplicateMember): number {
    return [m.artist, m.title, m.mix, m.label, m.year].filter((v) => v !== null && v !== '').length
  }

</script>

<svelte:window onkeydown={keydown} />

<div class="page dupes">
  <PageHeader title="Duplicates" subtitle="The same song more than once: keep the best copy, quarantine the rest.">
    <button onclick={findAgain}><RefreshCw size={15} /> Search again</button>
  </PageHeader>

  {#if summary}
    <p class="lead">
      {#if openCount}
        <strong>{f.count(openCount)}</strong> group{openCount === 1 ? '' : 's'} to review ·
        <strong>{f.count(summary.extra_files)}</strong> extra file{summary.extra_files === 1 ? '' : 's'} ·
        <strong>{f.bytes(summary.reclaimable_bytes)}</strong> can be freed
      {:else}
        No open duplicate groups.
      {/if}
    </p>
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
    {#if status === 'open'}
      <button disabled={!summary?.counts.open.exact} onclick={() => resolveBulk({ kind: 'exact' })}
        >Resolve all exact copies ({f.count(summary?.counts.open.exact ?? 0)})</button
      >
      <button disabled={!highConfidence} onclick={() => resolveBulk({ min_confidence: 0.95 })}
        >Resolve all ≥ 95 % ({f.count(highConfidence)})</button
      >
    {/if}
  </div>

  {#if status === 'open' && groups.length}
    <p class="muted small keys">
      Keys: <kbd>J</kbd>/<kbd>K</kbd> next/previous · <kbd>1</kbd>–<kbd>9</kbd> choose the file to keep ·
      <kbd>Enter</kbd> resolve · <kbd>N</kbd> not duplicates · <kbd>Space</kbd> play. Resolving moves the other files to
      quarantine (never deletes) after you confirm.
    </p>
  {/if}

  <div class="list" bind:this={listEl}>
    {#each groups as g, i (g.id)}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <section class={['card group', { current: i === cur }]} data-index={i} onclick={() => (cur = i)}>
        <header>
          <span class="badge" title={KIND_HELP[g.kind]}>{KIND_LABELS[g.kind] ?? g.kind}</span>
          <span class="muted">{g.confidence !== null ? `${Math.round(g.confidence * 100)} % sure` : ''}</span>
          {#if g.status === 'open' && g.reclaimable_bytes}<span class="muted">· frees {f.bytes(g.reclaimable_bytes)}</span>{/if}
          <span class="spacer"></span>
          {#if g.status === 'open'}
            <button class="small primary" onclick={() => resolve(g)} title="Move the other files to quarantine (Enter)"
              >Resolve</button
            >
            <button class="small" onclick={() => setStatus(g, 'ignored')} title="These are different tracks (N)"
              >Not duplicates</button
            >
            <button class="small link" onclick={() => focusGroup(i + 1)} title="Decide later (J)">Skip</button>
          {:else if g.status === 'ignored'}
            <button class="small" onclick={() => setStatus(g, 'open')}>They are duplicates after all</button>
          {:else}
            <a class="small" href="#/history">See History to undo</a>
          {/if}
        </header>
        <table class="members">
          <tbody>
            {#each g.members as m, k (m.id)}
              <tr class={{ keeper: m.id === g.keeper_track_id, gone: m.status !== 'present' }}>
                <td class="key muted">{k < 9 ? k + 1 : ''}</td>
                <td>
                  <button
                    class={['star', { on: m.id === g.keeper_track_id }]}
                    disabled={g.status !== 'open'}
                    onclick={(e) => (e.stopPropagation(), setKeeper(g, m))}
                    title={m.id === g.keeper_track_id ? (g.keeper_source === 'user' ? 'Your choice to keep' : 'Suggested to keep') : 'Keep this one instead'}
                    aria-label="Keep this file">{m.id === g.keeper_track_id ? '★' : '☆'}</button
                  >
                </td>
                <td>
                  <button
                    class={['playbtn', { playing: player.track?.id === m.id && player.playing }]}
                    onclick={(e) => (e.stopPropagation(), play(m, { list: fromList(g.members) }))}
                    title="Listen"><PlayIcon playing={player.track?.id === m.id && player.playing} size={12} /></button
                  >
                </td>
                <td class="name">
                  <div>{m.artist ?? '?'} – {m.title ?? m.filename}{m.mix ? ` (${m.mix})` : ''}</div>
                  <div class="mono path" title={m.path}>{m.path}</div>
                  {#if m.id === g.keeper_track_id && m.reasons.length}
                    <div class="reasons">{m.reasons.filter((r) => r.points > 0).map((r) => r.text).join(' · ')}</div>
                  {/if}
                </td>
                <td class="fmt">{(m.ext ?? '').toUpperCase()} {f.bitrate(m)}</td>
                <td class="nowrap">
                  {quality(m)}
                  {#if m.quality_verdict && m.quality_verdict !== 'ok' && f.VERDICTS[m.quality_verdict]}
                    <span class="badge tone-{f.VERDICTS[m.quality_verdict].tone}">{f.VERDICTS[m.quality_verdict].label}</span>
                  {/if}
                </td>
                <td class="num">{f.duration(m.duration_s)}</td>
                <td class="num" title="Tags filled in: artist, title, mix, label, year">{tagCount(m)}/5 tags</td>
                <td class="num">{f.bytes(m.size_bytes)}</td>
                <td class="num score" title={m.reasons.map((r) => `${r.text}: ${r.points > 0 ? '+' : ''}${r.points}`).join('\n')}
                  >{m.score !== null ? Math.round(m.score) : ''}</td
                >
              </tr>
            {/each}
          </tbody>
        </table>
      </section>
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

<style>
  .dupes {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
  .spacer {
    flex: 1;
  }
  .lead {
    margin: 0.6rem 0;
  }
  .bar {
    margin-bottom: 0.5rem;
    flex-wrap: wrap;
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
  .keys {
    margin: 0.2rem 0 0.6rem;
  }
  kbd {
    border: 1px solid var(--border);
    border-radius: 3px;
    padding: 0 0.25rem;
    font-size: 0.8rem;
  }
  .list {
    overflow: auto;
    flex: 1;
    min-height: 0;
    padding-bottom: 2rem;
  }
  .group {
    margin-bottom: 0.6rem;
    padding: 0.6rem 0.8rem;
    border-left: 3px solid transparent;
  }
  .group.current {
    border-left-color: var(--accent);
  }
  header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.4rem;
  }
  .members {
    width: 100%;
    border-collapse: collapse;
  }
  .members td {
    padding: 0.25rem 0.4rem;
    vertical-align: top;
    border-top: 1px solid var(--border);
  }
  .members tr.keeper td {
    background: color-mix(in srgb, var(--accent) 10%, transparent);
  }
  .members tr.gone td {
    opacity: 0.5;
  }
  .key {
    width: 1.2rem;
    font-size: 0.8rem;
  }
  .name {
    width: 100%;
    max-width: 0;
  }
  .name > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .path {
    font-size: 0.78rem;
    color: var(--muted);
  }
  .reasons {
    font-size: 0.8rem;
    color: var(--accent);
  }
  .fmt,
  .num,
  .nowrap {
    white-space: nowrap;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .score {
    color: var(--muted);
  }
  .star,
  .playbtn {
    border: none;
    background: none;
    padding: 0 0.2rem;
    color: var(--muted);
  }
  .star.on {
    color: var(--accent);
  }
  .star:disabled {
    cursor: default;
    opacity: 1;
  }
  .playbtn.playing,
  .playbtn:hover {
    color: var(--accent);
  }
</style>
