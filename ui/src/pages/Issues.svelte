<script lang="ts">
  // Files that need attention, one kind of problem at a time, the most serious first (D-030,
  // UI_PLAN U12): what it means, what to do, and the songs, each to be heard where it matters.
  import Splitter from '../components/Splitter.svelte'
  import { paneWidth } from '../lib/panes.svelte'
  import { ask } from '../lib/ask.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import Artwork from '../components/Artwork.svelte'
  import FormatBadge from '../components/FormatBadge.svelte'
  import Loading from '../components/Loading.svelte'
  import MiniWave from '../components/MiniWave.svelte'
  import Select from '../components/Select.svelte'
  import {
    Archive,
    ClipboardList,
    Eye,
    EyeOff,
    ExternalLink,
    Info,
    Lightbulb,
    Layers,
    ListChecks,
    OctagonX,
    PanelRightOpen,
    RefreshCw,
    ShoppingBag,
    Sparkles,
    TriangleAlert,
  } from '@lucide/svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount, untrack } from 'svelte'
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
      fix: 'Quarantine it, and download the song again if you still want it.',
      quarantine: true,
    },
    truncated: {
      what: 'The music ends before the length the file claims: usually a download that broke off. It would stop in the middle of your set.',
      fix: 'Play the end to be sure. Then quarantine it and download the song again.',
      shopping: true,
      quarantine: true,
    },
    dropouts: {
      what: 'For a moment there is no sound at all, in the middle of loud music. Usually a damaged download or a bad CD copy; sometimes the producer wanted it that way.',
      fix: 'Press the time to listen. Sounds like a fault? Download the song again and quarantine this file. Meant to be? Ignore it.',
      shopping: true,
      quarantine: true,
    },
    mono_bass_loss: {
      what: 'Left and right cancel each other out in the bass. On headphones it sounds fine; on a club system that adds both sides up, the kick or bass gets thin.',
      fix: 'Get another version or master if you can. Otherwise keep it for places you know play in stereo.',
      shopping: true,
    },
    long_silence: {
      what: 'At least 3 seconds of silence inside the song, or 5 at its start: a hidden song, a bad edit or a long lead-in.',
      fix: 'Good to know before you play it. Listen, then ignore the ones that are fine.',
    },
    missing_file: {
      what: 'The file was moved or deleted outside Cratewise since the last scan.',
      fix: 'Moved it? Scan again: Cratewise recognises moved files. Deleted on purpose? Ignore it.',
    },
    fake_lossless: {
      what: 'A FLAC/WAV/AIFF made from an MP3: the size of lossless, the sound of the MP3 it came from.',
      fix: 'Get a real lossless copy: put them on your shopping list. Once one is in your library, Upgrades swaps it in.',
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
      fix: 'Get a better copy: put them on your shopping list. Once one is in your library, Upgrades swaps it in.',
      shopping: true,
    },
    missing_tags: {
      what: 'No artist or title tag: hard to find on the CDJs and in Rekordbox.',
      fix: 'Open a song and fill in the details (pencil under Details), or select several in the library and press E. Suggestions from other copies wait on the Review page. Cratewise keeps your values; writing them into the files comes in a later version.',
    },
    quiet: {
      what: 'At least 6 dB quieter than the middle of your library. Between two loud songs the floor notices.',
      fix: 'Turn up the gain on the mixer by about the number shown. A newer master is often louder.',
    },
    clipping: {
      what: 'Many samples hit the ceiling, which can sound harsh. Loud club masters clip a little anyway.',
      fix: 'Usually nothing to do. If you have another master of the song, prefer that one.',
    },
    bpm_mismatch: {
      what: 'The BPM in the tag differs from what Cratewise measured: often half/double tempo or an old tag.',
      fix: 'Rekordbox analyses the BPM itself, so this rarely matters. Listen if unsure, then ignore.',
    },
    tiny_file: {
      what: 'Shorter than 30 seconds: often a preview, an intro or a broken download.',
      fix: "Listen, and quarantine the ones that aren't real songs.",
      quarantine: true,
    },
  }

  let kinds = $state<IssueKind[]>([])
  let failed = $state<string | null>(null)
  let known = $state(false) // the counts are there
  let listed = $state(false) // the list belongs to what is chosen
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

  const status = $derived(route.params.get('status') === 'ignored' ? 'ignored' : 'open')
  // Nothing chosen: the most serious problem there is, and the next one once it is empty.
  const ORDER: Record<string, number> = { problem: 0, warning: 1, info: 2 }
  const sorted = $derived([...kinds].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]))
  const chosen = $derived(route.params.get('kind'))
  const kind = $derived(chosen === 'all' ? '' : (chosen ?? sorted.find((k) => (status === 'open' ? k.open : k.ignored))?.kind ?? ''))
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
      known = true
      failed = null
    } catch (e) {
      if (known) say(errorText(e), true)
      else failed = errorText(e)
    }
  }

  let ticket = 0
  async function load(append = false) {
    const mine = ++ticket
    loading = true
    try {
      const page = await api.get<{ items: IssueItem[]; total: number }>('/api/issues', {
        kind: kind || null,
        status,
        limit: PAGE,
        offset: append ? items.length : 0,
      })
      if (mine !== ticket) return
      listed = true
      items = append ? [...items, ...page.items] : page.items
      total = page.total
      if (!append) selected = new Set()
    } catch (e) {
      if (mine !== ticket) return
      if (append) say(errorText(e), true)
      else failed = errorText(e)
    } finally {
      if (mine === ticket) loading = false
    }
  }
  function retry() {
    failed = null
    loadKinds()
    load()
  }

  $effect(() => {
    void [kind, status]
    if (!known) return
    // Emptied at once: "Ignore all" must never mean the group that was here before.
    listed = false
    items = []
    total = 0
    selected = new Set()
    untrack(() => void load())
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
      const undo = async () => {
        try {
          await api.put('/api/issues/status', { ids, status: next === 'open' ? 'ignored' : 'open' })
          await Promise.all([loadKinds(), load()])
        } catch (e) {
          say(errorText(e), true)
        }
      }
      toast(next === 'ignored' ? `Ignored ${ids.length}. They stay hidden, even after the next check.` : 'Shown again.', { action: { label: 'Undo', run: undo } })
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function quarantineTargets() {
    quarantineTracks([...new Set(targets.map((i) => i.track_id))], () => load())
  }

  /** The selection; nothing selected: the whole group, not only the rows loaded so far. */
  async function everyTarget(): Promise<IssueItem[] | null> {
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
        say(errorText(e), true)
        return null
      }
    }
    return list
  }

  /** On the list of better copies to get; Upgrades says so when one comes in. */
  async function getBetter() {
    const list = await everyTarget()
    if (!list) return
    try {
      const put = (ids: number[], wanted: boolean) => api.put<{ changed: number[] }>('/api/upgrades/wanted', { track_ids: ids, wanted })
      const { changed } = await put([...new Set(list.map((i) => i.track_id))], true)
      if (!changed.length) return say(list.length === 1 ? 'It is on the shopping list already.' : 'They are all on the shopping list already.')
      toast(`${f.plural(changed.length, 'song')} on the shopping list. Upgrades tells you when a better copy is here.`, {
        action: { label: 'Undo', run: () => void put(changed, false).catch((e) => say(errorText(e), true)) },
      })
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function copyShoppingList() {
    const list = await everyTarget()
    if (!list) return
    const lines = [...new Set(list.map((i) => `${i.artist || '?'} – ${i.title || i.filename}${i.mix ? ` (${i.mix})` : ''}`))]
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      say(`Copied ${lines.length} song${lines.length === 1 ? '' : 's'} as a shopping list.`)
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
  const visibleKinds = $derived(sorted.filter((k) => countFor(k) || kind === k.kind))
  const suggested = $derived(items.filter((i) => i.suggestion).length)
</script>

{#snippet sevIcon(severity: string, size: number)}
  {#if severity === 'problem'}<OctagonX {size} class="tone-bad" />{:else if severity === 'warning'}<TriangleAlert
      {size}
      class="tone-warn"
    />{:else}<Info {size} class="tone-muted" />{/if}
{/snippet}

<div class="page issues">
  <PageHeader title="Issues" subtitle="Files that need attention, the most serious first.">
    <Select label="Show" value={status} options={[{ value: 'open', label: `Open (${f.count(totalOpen)})` }, { value: 'ignored', label: `Ignored (${f.count(totalIgnored)})` }]} onchange={(v) => go({ status: v === 'ignored' ? v : '', kind: '' })} />
    <button onclick={recheck}><RefreshCw size={16} /> Check again</button>
  </PageHeader>

  {#if failed || !known}
    <Loading error={failed} onretry={retry} rows={8} />
  {:else if !visibleKinds.length}
    <EmptyState
      icon={Sparkles}
      title={status === 'open' ? 'No issues' : 'Nothing ignored'}
      text={status === 'open' ? 'Every file is fine. New problems show up here after the next scan or analysis.' : undefined}
    />
  {:else}
  <div class="desk" style:--list={paneWidth('problems', 'clamp(210px, 19vw, 280px)', 180, 620)}>
    <nav aria-label="Problems">
      {#each visibleKinds as k (k.kind)}
        <button class={{ on: kind === k.kind }} aria-current={kind === k.kind ? 'true' : undefined} onclick={() => go({ kind: k.kind })}>
          {@render sevIcon(k.severity, 18)}<span class="clip">{k.label}</span><span class="num">{f.count(countFor(k))}</span>
        </button>
      {/each}
      <button class={['all', { on: !kind }]} aria-current={!kind ? 'true' : undefined} onclick={() => go({ kind: 'all' })}>
        <Layers size={18} /><span class="clip">All together</span><span class="num">{f.count(status === 'open' ? totalOpen : totalIgnored)}</span>
      </button>
    </nav>
    <Splitter name="problems" label="Width of the list of problems" sizes="before" min={180} rest={620} />

    <section class="main" aria-label={current?.label ?? 'All together'}>
      <header>
        <h2>{current?.label ?? 'All together'} <span class="num">{f.count(total)}</span></h2>
        {#if help}
          <p>{help.what}</p>
          <p class="fix"><Lightbulb size={18} /> {help.fix}</p>
          {#if kind === 'missing_tags' && suggested}
            <p class="muted">Suggestions found for {f.count(suggested)} of the {f.count(items.length)} shown.</p>
          {/if}
        {/if}
      </header>

      {#if items.length}
        <div class="acts">
          {#if status === 'open'}
            {#if kind === 'missing_tags' && !selected.size}
              <a class="button primary" href={href('review', { kind: 'detail' })}><ListChecks size={16} /> Review the suggestions</a>
            {/if}
            {#if help?.shopping}
              <button class="primary" onclick={getBetter}><ShoppingBag size={16} /> Get {selected.size === 1 || (!selected.size && total === 1) ? 'a better copy' : 'better copies'}</button>
              <button onclick={copyShoppingList}><ClipboardList size={16} /> Copy as text</button>
            {/if}
            {#if help?.quarantine || selected.size}
              <button class={{ primary: !help?.shopping && !!help?.quarantine }} onclick={quarantineTargets}><Archive size={16} /> {selected.size ? `Quarantine ${f.count(selected.size)}…` : 'Quarantine…'}</button>
            {/if}
            <button disabled={!selected.size && !kind} onclick={ignoreTargets}
              ><EyeOff size={16} /> {selected.size ? `Ignore ${f.count(selected.size)}` : targets.length === 1 ? 'Ignore' : `Ignore all ${f.count(targets.length)}`}</button
            >
          {:else}
            <button class="primary" onclick={() => setStatus(targets.map((i) => i.id), 'open')}><Eye size={16} /> Show {selected.size || 'all'} again</button>
          {/if}
          {#if selected.size}<span class="muted">{f.count(selected.size)} selected</span><button class="ghost" onclick={() => (selected = new Set())}>Clear</button>{/if}
        </div>
      {/if}

      {#if !listed}
        <Loading />
      {:else if items.length}
        <table>
          <thead class="sr-only">
            <tr><th>Select</th><th>Song</th><th>{kind === 'missing_tags' ? 'Suggested fix' : 'Problem'}</th><th>Format</th><th>Actions</th></tr>
          </thead>
          <tbody>
            {#if items.length > 1}
              <tr class="pickall"><td colspan="5"><label><input type="checkbox" checked={selected.size === items.length} indeterminate={selected.size > 0 && selected.size < items.length} onchange={toggleAll} /> Select all {f.count(items.length)}{items.length < total ? ` shown of ${f.count(total)}` : ''}</label></td></tr>
            {/if}
            {#each items as i (i.id)}
              {@const on = player.track?.id === i.track_id && player.playing}
              {@const name = i.title || i.filename}
              <tr class={{ sel: selected.has(i.id) }}>
                <td class="cb"><label><input type="checkbox" checked={selected.has(i.id)} onchange={() => toggle(i.id)} aria-label="Select {name}" /></label></td>
                <td class="track">
                  <div>
                    <button class="pic" onclick={() => play(asPlaying(i), { list: neighbours })} disabled={i.kind === 'missing_file'} aria-label="{on ? 'Pause' : 'Listen to'} {name}">
                      <Artwork trackId={i.track_id} size={44} seed={i.artist} radius="var(--radius-sm)" /><span class={['disc', { on }]}><PlayIcon playing={on} size={16} /></span>
                    </button>
                    <span class="who" title={i.path}><b class="clip">{name}{#if i.mix}{' '}<i>{i.mix}</i>{/if}</b><span class="clip">{i.artist || 'Unknown artist'}</span></span>
                  </div>
                </td>
                <td class="problem">
                  {#if i.suggestion}
                    {@render suggestion(i)}
                  {:else}
                    {#if !kind}{@render sevIcon(i.severity, 16)}{/if}
                    <span>{i.details.text ?? i.kind}</span>
                    {#if typeof i.details.at === 'number' && i.kind !== 'missing_file' && i.duration_s}
                      {@const at = i.details.at}
                      <button class="spot" onclick={() => listenAt(i, at)}>
                        <MiniWave trackId={i.track_id} width={220} height={28} /><i style:left="{(100 * at) / i.duration_s}%"></i>
                        <span>Listen there</span>
                      </button>
                    {/if}
                  {/if}
                </td>
                <td class="fmt"><FormatBadge ext={i.ext} lossless={null} />{i.bitrate_kbps ? ` ${i.bitrate_kbps} kbps` : ''}</td>
                <td class="more">
                  <a class="button icon" href={href('library', { track: i.track_id })} title="Show in the library" aria-label="Show {name} in the library"><PanelRightOpen size={17} /></a>
                  {#if status === 'open'}
                    <button class="icon" onclick={() => setStatus([i.id], 'ignored')} title="Ignore" aria-label="Ignore {name}"><EyeOff size={17} /></button>
                  {:else}
                    <button class="icon" onclick={() => setStatus([i.id], 'open')} title="Show again" aria-label="Show {name} again"><Eye size={17} /></button>
                  {/if}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
        {#if items.length < total}
          <button class="next" disabled={loading} onclick={() => load(true)}>Show more ({f.count(total - items.length)} left)</button>
        {/if}
      {:else}
        <EmptyState icon={Sparkles} title="Nothing left here" text="Choose another problem on the left." />
      {/if}
    </section>
  </div>
  {/if}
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
  nav {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    overflow: auto;
  }
  nav button {
    display: grid;
    flex: none;
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: var(--s-4);
    min-height: var(--control-l);
    padding: 0 var(--s-5);
    background: none;
    text-align: left;
    font-weight: 500;
  }
  nav button:hover:not(:disabled) {
    background: var(--surface-2);
  }
  nav button.on {
    background: var(--accent-row);
    font-weight: 600;
  }
  nav .num {
    color: var(--muted);
  }
  nav .all {
    margin-top: var(--s-5);
    color: var(--muted);
  }
  .main {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    min-width: 0;
    min-height: 0;
    overflow: auto;
    padding: 0 var(--s-2) var(--s-7);
  }
  .main > :global(*) {
    flex: none;
  }
  header {
    display: grid;
    gap: var(--s-4);
    max-width: 78ch;
  }
  h2 {
    margin: 0;
    font-size: var(--t-6);
    line-height: 1.15;
  }
  h2 .num {
    font-weight: 400;
    color: var(--faint);
  }
  .fix {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: var(--s-4);
    color: var(--muted);
  }
  .fix :global(svg) {
    margin-top: var(--s-1);
    color: var(--warn);
  }
  .acts {
    position: sticky;
    top: 0;
    z-index: 2;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-4) 0;
    background: var(--bg);
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  td {
    height: 64px;
    padding: 0 var(--s-6) 0 0;
  }
  .pickall td {
    height: var(--control);
    color: var(--muted);
  }
  tr:not(.pickall):hover td {
    background: var(--surface);
  }
  tr.sel td,
  tr.sel:hover td {
    background: var(--accent-row);
  }
  label {
    display: inline-flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
    padding-left: var(--s-4);
    cursor: pointer;
  }
  .cb {
    width: 1%;
    padding-right: var(--s-4);
  }
  .track {
    width: 36%;
    max-width: 0;
  }
  .track > div {
    display: flex;
    align-items: center;
    gap: var(--s-5);
  }
  .who {
    display: grid;
    min-width: 0;
    color: var(--muted);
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
  .pic {
    position: relative;
    flex: none;
    height: auto;
    padding: 0;
    background: none;
  }
  .disc {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    border-radius: var(--radius-sm);
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
  }
  tr:hover .pic:enabled .disc,
  .pic:focus-visible .disc,
  .disc.on {
    opacity: 0.88;
  }
  .problem > :global(svg) {
    margin-right: var(--s-3);
    vertical-align: -3px;
  }
  .spot {
    position: relative;
    display: block;
    width: 220px;
    height: 28px;
    min-height: 28px;
    margin: var(--s-3) 0;
    padding: 0;
    background: none;
    border-radius: 0;
  }
  .spot > i {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 3px;
    background: var(--bad-fill);
  }
  .spot span {
    position: absolute;
    left: calc(100% + var(--s-5));
    white-space: nowrap;
    text-decoration: underline;
  }
  .fmt {
    width: 1%;
    white-space: nowrap;
    color: var(--muted);
  }
  .more {
    width: 1%;
    padding-right: var(--s-3);
    white-space: nowrap;
  }
  .next {
    align-self: center;
  }
  .suggest {
    display: grid;
    gap: var(--s-1);
  }
  .sugg {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-1) var(--s-3);
  }
  .sugg :global(svg:first-child) {
    flex: none;
    color: var(--warn);
  }
  .sugg a {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
  }
</style>
