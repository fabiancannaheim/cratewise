<script lang="ts">
  // Issues grouped by problem (UI_PLAN 4.7, D-030): each group explains itself in plain
  // words, says what to do about it, and offers the actions that make sense for it.
  import { ask } from '../lib/ask.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import FormatBadge from '../components/FormatBadge.svelte'
  import {
    Archive,
    ClipboardList,
    Eye,
    EyeOff,
    ExternalLink,
    Info,
    Lightbulb,
    OctagonX,
    PanelRightOpen,
    RefreshCw,
    Sparkles,
    TriangleAlert,
  } from '@lucide/svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type IssueItem, type IssueKind } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { play, player, seek, type Neighbours, type Playing } from '../lib/player.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { href, replaceParams, route } from '../lib/router.svelte'

  const PAGE = 200

  type Help = { what: string; fix: string; shopping?: boolean; quarantine?: boolean }
  const HELP: Record<string, Help> = {
    unreadable: {
      what: "The file is broken or isn't audio: neither Cratewise nor your CDJs can play it.",
      fix: 'Quarantine it, and download the track again if you still want it.',
      quarantine: true,
    },
    truncated: {
      what: 'The music ends before the length the file claims: usually a download that broke off. It would stop in the middle of your set.',
      fix: 'Play the end to be sure. Then quarantine it and download the track again.',
      shopping: true,
      quarantine: true,
    },
    dropouts: {
      what: 'For a moment there is no sound at all, in the middle of loud music. Usually a damaged download or a bad CD copy; sometimes the producer wanted it that way.',
      fix: 'Press the time to listen. Sounds like a fault? Download the track again and quarantine this file. Meant to be? Ignore it.',
      shopping: true,
      quarantine: true,
    },
    mono_bass_loss: {
      what: 'Left and right cancel each other out in the bass. On headphones it sounds fine; on a club system that adds both sides up, the kick or bass gets thin.',
      fix: 'Get another version or master if you can. Otherwise keep it for places you know play in stereo.',
      shopping: true,
    },
    long_silence: {
      what: 'At least 3 seconds of silence inside the track, or 5 at its start: a hidden track, a bad edit or a long lead-in.',
      fix: 'Good to know before you play it. Listen, then ignore the ones that are fine.',
    },
    missing_file: {
      what: 'The file was moved or deleted outside Cratewise since the last scan.',
      fix: 'Moved it? Scan again: Cratewise recognises moved files. Deleted on purpose? Ignore it.',
    },
    fake_lossless: {
      what: 'A FLAC/WAV/AIFF made from an MP3: the size of lossless, the sound of the MP3 it came from.',
      fix: 'Get a real lossless copy (copy the list below as a shopping list). Quarantine the fake once you have it.',
      shopping: true,
      quarantine: true,
    },
    suspicious_lossless: {
      what: 'Lossless, but the sound stops around 20 kHz. Maybe made from a 320 kbps MP3, maybe just how it was mastered.',
      fix: 'Listen, and look at the spectrum under Details. Ignore the ones that are fine.',
      shopping: true,
    },
    low_bitrate: {
      what: 'Below club quality: under 256 kbps, or made from a weaker source. Sounds thin on a big system.',
      fix: 'Get a better copy: copy the list below as a shopping list.',
      shopping: true,
    },
    missing_tags: {
      what: 'No artist or title tag: hard to find on the CDJs and in Rekordbox.',
      fix: 'Open a track and fill in the details (pencil under Details), or select several in the library and press E. Suggestions from other copies wait on the Review page. Cratewise keeps your values; writing them into the files comes in a later version.',
    },
    quiet: {
      what: 'At least 6 dB quieter than the middle of your library. Between two loud tracks the floor notices.',
      fix: 'Turn up the gain on the mixer by about the number shown. A newer master is often louder.',
    },
    clipping: {
      what: 'Many samples hit the ceiling, which can sound harsh. Loud club masters clip a little anyway.',
      fix: 'Usually nothing to do. If you have another master of the track, prefer that one.',
    },
    bpm_mismatch: {
      what: 'The BPM in the tag differs from what Cratewise measured: often half/double tempo or an old tag.',
      fix: 'Rekordbox analyses the BPM itself, so this rarely matters. Listen if unsure, then ignore.',
    },
    tiny_file: {
      what: 'Shorter than 30 seconds: often a preview, an intro or a broken download.',
      fix: "Listen, and quarantine the ones that aren't real tracks.",
      quarantine: true,
    },
  }

  let kinds = $state<IssueKind[]>([])
  let items = $state<IssueItem[]>([])
  let total = $state(0)
  let selected = $state(new Set<number>())
  let loading = $state(false)

  const asPlaying = (i: IssueItem): Playing => ({
    id: i.track_id, artist: i.artist, title: i.title, mix: i.mix, duration_s: i.duration_s,
  }) // prettier-ignore
  const neighbours: Neighbours = (id, step) => {
    const playable = items.filter((x) => x.kind !== 'missing_file')
    const k = playable.findIndex((x) => x.track_id === id)
    return k < 0 || !playable[k + step] ? undefined : asPlaying(playable[k + step])
  }

  const kind = $derived(route.params.get('kind') ?? '')
  const status = $derived(route.params.get('status') === 'ignored' ? 'ignored' : 'open')
  const current = $derived(kinds.find((k) => k.kind === kind))
  const help = $derived(kind ? HELP[kind] : undefined)

  /** A little before the fault, so it is heard coming. */
  function listenAt(i: IssueItem, at: number) {
    const from = Math.max(0, at - 3)
    if (player.track?.id === i.track_id) {
      seek(from)
      if (!player.playing) play(asPlaying(i))
    } else play(asPlaying(i), { startAt: from, list: neighbours })
  }

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function loadKinds() {
    try {
      kinds = await api.get<IssueKind[]>('/api/issues/summary')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function load(append = false) {
    loading = true
    try {
      const page = await api.get<{ items: IssueItem[]; total: number }>('/api/issues', {
        kind: kind || null,
        status,
        limit: PAGE,
        offset: append ? items.length : 0,
      })
      items = append ? [...items, ...page.items] : page.items
      total = page.total
      if (!append) selected = new Set()
    } catch (e) {
      say(errorText(e), true)
    } finally {
      loading = false
    }
  }

  $effect(() => {
    void [kind, status]
    load()
  })

  onMount(() => {
    loadKinds()
    return whenJobFinishes(() => {
      loadKinds()
      load()
    })
  })

  function go(next: { kind?: string; status?: string }) {
    const p = new URLSearchParams(route.params)
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v)
      else p.delete(k)
    }
    replaceParams(p)
  }

  function toggle(id: number) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    selected = next
  }

  function toggleAll() {
    selected = selected.size === items.length ? new Set() : new Set(items.map((i) => i.id))
  }

  /** The selection, or everything shown when nothing is selected. */
  const targets = $derived(selected.size ? items.filter((i) => selected.has(i.id)) : items)

  async function setStatus(ids: number[], next: 'open' | 'ignored') {
    try {
      await api.put('/api/issues/status', { ids, status: next })
      items = items.filter((i) => !ids.includes(i.id))
      total -= ids.length
      selected = new Set()
      loadKinds()
      say(next === 'ignored' ? `Ignored ${ids.length}. They stay hidden, even after the next check.` : 'Shown again.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function quarantineTargets() {
    quarantineTracks([...new Set(targets.map((i) => i.track_id))], () => load())
  }

  async function copyShoppingList() {
    // Nothing selected: the whole group, not only the rows loaded so far.
    let list = targets
    if (!selected.size && items.length < total) {
      list = [...items]
      try {
        while (list.length < total) {
          const page = await api.get<{ items: IssueItem[] }>('/api/issues', { kind: kind || null, status, limit: 500, offset: list.length })
          if (!page.items.length) break
          list.push(...page.items)
        }
      } catch (e) {
        return say(errorText(e), true)
      }
    }
    const lines = [...new Set(list.map((i) => `${i.artist || '?'} – ${i.title || i.filename}${i.mix ? ` (${i.mix})` : ''}`))]
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      say(`Copied ${lines.length} track${lines.length === 1 ? '' : 's'} as a shopping list.`)
    } catch {
      say("Couldn't copy to the clipboard.", true)
    }
  }

  async function ignoreTargets() {
    const n = targets.length
    if (!selected.size && n > 1 && !(await ask({ title: `Ignore all ${n} shown?`, text: 'They stay hidden, even after the next check.', action: `Ignore ${n}` }))) return
    setStatus(
      targets.map((i) => i.id),
      'ignored',
    )
  }

  async function recheck() {
    try {
      await api.post('/api/jobs', { kind: 'find_issues' })
      say('Checking: progress is shown on the left.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  const countFor = (k: IssueKind) => (status === 'open' ? k.open : k.ignored)
  const totalOpen = $derived(kinds.reduce((s, k) => s + k.open, 0))
  const totalIgnored = $derived(kinds.reduce((s, k) => s + k.ignored, 0))
  const visibleKinds = $derived(kinds.filter((k) => countFor(k) || kind === k.kind))
  const suggested = $derived(items.filter((i) => i.suggestion).length)
</script>

{#snippet sevIcon(severity: string, size: number)}
  {#if severity === 'problem'}<OctagonX {size} class="tone-bad" />{:else if severity === 'warning'}<TriangleAlert
      {size}
      class="tone-warn"
    />{:else}<Info {size} class="tone-muted" />{/if}
{/snippet}

<div class="page issues">
  <PageHeader title="Issues" subtitle="Files that need attention, grouped by problem, with what to do about each.">
    <label class="small toggle">
      <input
        type="checkbox"
        checked={status === 'ignored'}
        onchange={(e) => go({ status: (e.target as HTMLInputElement).checked ? 'ignored' : '' })}
      />
      Show ignored
    </label>
    <button onclick={recheck}><RefreshCw size={15} /> Check again</button>
  </PageHeader>

  <div class="layout">
    <nav class="groups" aria-label="Problems">
      <button class={['group', { active: !kind }]} onclick={() => go({ kind: '' })}>
        <span class="g-ico"><Sparkles size={16} /></span>
        <span class="g-name">All problems</span>
        <span class="g-n">{f.count(status === 'open' ? totalOpen : totalIgnored)}</span>
      </button>
      {#each visibleKinds as k (k.kind)}
        <button class={['group', { active: kind === k.kind }]} onclick={() => go({ kind: k.kind })}>
          <span class="g-ico">{@render sevIcon(k.severity, 16)}</span>
          <span class="g-name">{k.label}</span>
          <span class="g-n">{f.count(countFor(k))}</span>
          {#if HELP[k.kind]}<span class="g-what">{HELP[k.kind].what}</span>{/if}
        </button>
      {/each}
    </nav>

    <div class="main">
      {#if current && help}
        <section class="card explain">
          <div class="ex-head">
            {@render sevIcon(current.severity, 20)}
            <h2>{current.label}</h2>
            <span class="muted">{f.count(total)} {status === 'ignored' ? 'ignored' : 'open'}</span>
          </div>
          <p>{help.what}</p>
          <p class="fix"><Lightbulb size={15} /> <span>{help.fix}</span></p>
          {#if kind === 'missing_tags' && suggested}
            <p class="muted small">Suggestions found for {f.count(suggested)} of the {f.count(items.length)} shown.</p>
          {/if}
        </section>
      {/if}

      <div class="toolbar">
        {#if items.length}
          <span class="muted"
            >{selected.size ? `${f.count(selected.size)} selected` : `${f.count(items.length)} shown`}{items.length < total
              ? ` of ${f.count(total)}`
              : ''}:</span
          >
          {#if status === 'open'}
            {#if help?.shopping}
              <button class="small" onclick={copyShoppingList}><ClipboardList size={14} /> Copy as shopping list</button>
            {/if}
            {#if help?.quarantine || selected.size}
              <button class="small" onclick={quarantineTargets}><Archive size={14} /> Quarantine…</button>
            {/if}
            <button class="small" disabled={!selected.size && !kind} onclick={ignoreTargets}
              ><EyeOff size={14} /> {selected.size ? 'Ignore' : `Ignore all ${targets.length}`}</button
            >
          {:else}
            <button class="small" onclick={() => setStatus(targets.map((i) => i.id), 'open')}>Show again</button>
          {/if}
        {/if}
      </div>

      <div class="table-wrap">
        {#if items.length}
          <table class="plain">
            <thead>
              <tr>
                <th class="cb">
                  <input
                    type="checkbox"
                    checked={items.length > 0 && selected.size === items.length}
                    onchange={toggleAll}
                    aria-label="Select all"
                  />
                </th>
                <th class="cb"><span class="sr-only">Play</span></th>
                <th>Track</th>
                <th>{kind === 'missing_tags' ? 'Suggested fix' : 'Problem'}</th>
                <th>Format</th>
                <th><span class="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {#each items as i (i.id)}
                <tr class={{ sel: selected.has(i.id) }}>
                  <td class="cb">
                    <input type="checkbox" checked={selected.has(i.id)} onchange={() => toggle(i.id)} aria-label="Select" />
                  </td>
                  <td class="cb">
                    <button
                      class="icon playbtn"
                      onclick={() => play(asPlaying(i), { list: neighbours })}
                      disabled={i.kind === 'missing_file'}
                      title="Listen"
                      aria-label="Listen"><PlayIcon playing={player.track?.id === i.track_id && player.playing} size={12} /></button
                    >
                  </td>
                  <td class="track">
                    <div>{i.artist || '?'} – {i.title || i.filename}{#if i.mix}{' '}<span class="muted">({i.mix})</span>{/if}</div>
                    <div class="path" title={i.path}>{i.filename}</div>
                  </td>
                  <td><div class="problem">
                    {#if !kind}<span class="kind-ico">{@render sevIcon(i.severity, 14)}</span>{/if}
                    {#if i.suggestion}
                      {@render suggestion(i)}
                    {:else}
                      <span>{i.details.text ?? i.kind}{#if typeof i.details.at === 'number' && i.kind !== 'missing_file'}{' '}<button class="link" onclick={() => listenAt(i, i.details.at as number)}>Listen there</button>{/if}</span>
                    {/if}
                  </div></td>
                  <td class="nowrap"><FormatBadge ext={i.ext} lossless={null} /> {i.bitrate_kbps ? `${i.bitrate_kbps} kbps` : ''}</td>
                  <td class="nowrap actions">
                    <a class="icon-link" href={href('library', { track: i.track_id })} title="Details" aria-label="Details"
                      ><PanelRightOpen size={15} /></a
                    >
                    {#if status === 'open'}
                      <button class="icon" onclick={() => setStatus([i.id], 'ignored')} title="Ignore" aria-label="Ignore"
                        ><EyeOff size={15} /></button
                      >
                    {:else}
                      <button class="icon" onclick={() => setStatus([i.id], 'open')} title="Show again" aria-label="Show again"
                        ><Eye size={15} /></button
                      >
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
          {#if items.length < total}
            <button class="more" disabled={loading} onclick={() => load(true)}>Show more ({f.count(total - items.length)} left)</button>
          {/if}
        {:else if !loading}
          <EmptyState
            icon={Sparkles}
            title={status === 'open' ? 'No issues here' : 'Nothing ignored'}
            text={status === 'open' ? 'Nice. New problems show up here after the next scan or analysis.' : undefined}
          />
        {/if}
      </div>
    </div>
  </div>
</div>

{#snippet fromCopy(c: { track_id: number; artist: string; title: string; mix: string | null })}
  <span class="sugg" title="Tags of another copy of this song (Duplicates)">
    <Lightbulb size={13} />
    <a href={href('library', { track: c.track_id })}>{c.artist} – {c.title}{c.mix ? ` (${c.mix})` : ''}</a>
    <span class="muted">from another copy</span>
  </span>
{/snippet}

{#snippet suggestion(i: IssueItem)}
  <div class="suggest">
    <span class="muted">{i.details.text}</span>
    {#if i.suggestion?.from_copy}{@render fromCopy(i.suggestion.from_copy)}{/if}
    {#if i.suggestion?.beatport_id}
      <span class="sugg">
        <Lightbulb size={13} />
        <a href="https://www.beatport.com/track/-/{i.suggestion.beatport_id}" target="_blank" rel="noopener noreferrer"
          >Look it up on Beatport <ExternalLink size={12} /></a
        >
        <span class="muted">(Beatport download #{i.suggestion.beatport_id})</span>
      </span>
    {/if}
  </div>
{/snippet}

<style>
  .issues {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .toggle {
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
    color: var(--muted);
  }
  .layout {
    display: grid;
    grid-template-columns: 290px minmax(0, 1fr);
    gap: var(--s-5);
    flex: 1;
    min-height: 0;
  }
  .groups {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
    overflow: auto;
    padding-bottom: var(--s-5);
  }
  .group {
    display: grid;
    grid-template-columns: 22px 1fr auto;
    align-items: center;
    gap: var(--s-1) var(--s-3);
    text-align: left;
    padding: var(--s-4) var(--s-4);
    border-radius: var(--radius-lg);
    background: none;
    white-space: normal;
    justify-content: stretch;
  }
  .group:hover:not(:disabled) {
    background: var(--surface);
  }
  .group.active {
    background: var(--accent-row);
    box-shadow: inset 3px 0 0 var(--accent);
  }
  .g-ico {
    display: grid;
    place-items: center;
  }
  .g-name {
    font-weight: 600;
  }
  .g-n {
    font-variant-numeric: tabular-nums;
    color: var(--muted);
    font-size: var(--t-2);
  }
  .g-what {
    grid-column: 2 / -1;
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--muted);
    line-height: 1.35;
  }
  .main {
    display: flex;
    flex-direction: column;
    min-height: 0;
    min-width: 0;
  }
  .explain {
    padding: var(--s-5) var(--s-6);
    margin-bottom: var(--s-4);
  }
  .ex-head {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .ex-head h2 {
    margin: 0;
  }
  .explain p {
    margin: var(--s-3) 0 0;
  }
  .fix {
    display: flex;
    gap: var(--s-3);
    align-items: flex-start;
    color: var(--text);
    background: var(--surface-2);
    border-radius: var(--radius);
    padding: var(--s-3) var(--s-4);
  }
  .fix :global(svg) {
    color: var(--warn);
    margin-top: var(--s-1);
    flex: none;
  }
  .toolbar {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: 34px;
    margin-bottom: var(--s-2);
    flex-wrap: wrap;
  }
  .table-wrap {
    overflow: auto;
    flex: 1;
    min-height: 0;
  }
  .cb {
    width: 1%;
  }
  .track {
    max-width: 300px;
  }
  td:has(.problem) {
    min-width: 230px;
  }
  .track > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .path {
    font-size: var(--t-2);
    color: var(--faint);
  }
  .problem {
    display: flex;
    gap: var(--s-3);
    align-items: flex-start;
  }
  .kind-ico {
    margin-top: var(--s-1);
  }
  .suggest {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .sugg {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-1) var(--s-2);
    font-size: var(--t-2);
  }
  .sugg > * {
    white-space: nowrap;
  }
  .sugg :global(svg:first-child) {
    color: var(--warn);
  }
  .sugg a {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
  }
  .nowrap {
    white-space: nowrap;
  }
  .actions {
    text-align: right;
    width: 1%;
  }
  .actions .icon {
    width: 26px;
    height: 26px;
  }
  .icon-link {
    display: inline-grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border-radius: var(--radius);
    color: var(--muted);
    vertical-align: middle;
  }
  .icon-link:hover {
    background: var(--surface-3);
    color: var(--text);
  }
  tr.sel td {
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
  .playbtn {
    width: 24px;
    height: 24px;
  }
  .more {
    margin: var(--s-4) 0;
  }
</style>
