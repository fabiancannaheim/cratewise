<script lang="ts">
  // Tidy folders (M23, D-053): gather the music in one main folder. Two questions, then a
  // picture of before and after, then the user says yes and a job moves. History (and the
  // message here) undoes it.
  import { ArrowRight, CircleCheck, Folder, FolderTree, TriangleAlert, Undo2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import ProtectedNote from '../components/ProtectedNote.svelte'
  import { protection } from '../lib/protection.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import { api, errorText, type Job, type Plan, type Root } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { counts } from '../lib/counts.svelte'
  import { bytes, count } from '../lib/format'
  import { jobState, whenJobDone } from '../lib/jobs.svelte'
  import { player, stop } from '../lib/player.svelte'
  import { undoBatch } from '../lib/quarantine.svelte'
  import { href } from '../lib/router.svelte'

  const STEP = 100
  const files = (n: number) => `${count(n)} file${n === 1 ? '' : 's'}`

  let roots = $state<Root[] | null>(null)
  let off = $state<number[]>([]) // music folders that stay as they are
  let target = $state('')
  let layout = $state<'year' | 'single'>('year')
  let plan = $state<Plan | null>(null)
  let error = $state<string | null>(null)
  let planning = $state(false)
  let shown = $state(STEP)
  let allFolders = $state(false)
  const FEW = 8
  let jobId = $state<number | null>(null)
  let batchId = $state<string | null>(null)
  let result = $state<{ done: number; failed: number } | null>(null)

  const job = $derived(jobState.jobs.find((j) => j.id === jobId))
  const moving = $derived(jobId !== null && !result)
  const pct = $derived(job?.total ? (100 * job.done) / job.total : 0)

  async function load() {
    try {
      const all = (await api.get<Root[]>('/api/roots')).filter((r) => r.enabled)
      if (!target && all.length) target = suggest(all)
      roots = all
    } catch (e) {
      error = errorText(e)
    }
  }

  /** One music folder: that one. Several: a new one beside the first. */
  function suggest(all: Root[]): string {
    const first = all[0].path
    const sep = first.includes('\\') ? '\\' : '/'
    const parent = first.slice(0, first.lastIndexOf(sep))
    return all.length === 1 || !parent ? first : `${parent}${sep}Library`
  }

  onMount(() => {
    load()
    return () => stopWaiting()
  })

  let stopWaiting = () => {}
  function moved(j: Job) {
    const r = j.result as { done?: number; failed?: number } | null
    if (j.status !== 'completed') error = j.message ?? 'The move stopped. History shows what was moved.'
    result = { done: r?.done ?? 0, failed: r?.failed ?? 0 }
    plan = null
    load()
  }

  // Another choice makes the shown plan wrong.
  $effect(() => {
    void [target, layout, off]
    plan = null
  })

  async function show() {
    const asked = [target, layout, off]
    planning = true
    error = null
    result = null
    jobId = null
    try {
      const p = await api.post<Plan>('/api/actions/tidy/plan', {
        target,
        layout,
        root_ids: roots!.filter((r) => !off.includes(r.id)).map((r) => r.id),
      })
      // Another choice was made meanwhile: this would show, and move, something else.
      if ([target, layout, off].some((x, i) => x !== asked[i])) return
      shown = STEP
      plan = p
    } catch (e) {
      error = errorText(e)
    } finally {
      planning = false
    }
  }

  async function move() {
    const p = plan
    if (!p?.plan_id) return
    const yes = await ask({
      title: `Move ${files(p.count)}?`,
      text: `Into ${p.folder}. Nothing is overwritten or deleted, and History can put everything back.`,
      action: 'Move files',
    })
    if (!yes) return
    // The browser keeps the loaded track's file open, and Windows won't move an open file.
    if (p.moves.some((m) => m.track_id === player.track?.id)) stop()
    try {
      const res = await api.post<{ batch_id: string; job: Job }>('/api/actions/apply', { plan_id: p.plan_id })
      batchId = res.batch_id
      jobId = res.job.id
      stopWaiting = whenJobDone(res.job.id, moved)
    } catch (e) {
      error = errorText(e)
      plan = null
    }
  }

  const inside = (path: string, folder: string) => path.slice(folder.length).replace(/^[\\/]/, '')
  const dirOf = (path: string) => path.slice(0, Math.max(0, path.search(/[\\/][^\\/]*$/)))
  /** Folders with the most files first: [folder, files]. */
  function folders(paths: string[]): [string, number][] {
    const n = new Map<string, number>()
    for (const p of paths) n.set(p, (n.get(p) ?? 0) + 1)
    return [...n]
  }
  const before = $derived(folders((plan?.moves ?? []).map((m) => dirOf(m.src))).sort((a, b) => b[1] - a[1]))
  const after = $derived(folders((plan?.moves ?? []).map((m) => dirOf(inside(m.dst, plan!.folder)))).sort((a, b) => b[0].localeCompare(a[0])))
  const last = (path: string) => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path
</script>

{#snippet side(title: string, list: [string, number][], full: boolean)}
  {@const most = Math.max(1, ...list.map((l) => l[1]))}
  <div class="side">
    <h3>{title} <span class="muted">{count(list.length)} folder{list.length === 1 ? '' : 's'}</span></h3>
    <ul>
      {#each allFolders ? list : list.slice(0, FEW) as [dir, n] (dir)}
        <li title={dir}>
          <Folder size={16} /><span class="dir">{full ? last(dir) : dir || last(plan!.folder)}</span><span class="muted num">{count(n)}</span>
          <i style:width="{(100 * n) / most}%"></i>
        </li>
      {/each}
    </ul>
    {#if !allFolders && list.length > FEW}<button class="link" onclick={() => (allFolders = true)}>and {count(list.length - FEW)} more</button>{/if}
  </div>
{/snippet}

<div class="page">
  <PageHeader title="Folders" subtitle="Gather your music in one place. You see every move first, and you can undo it." />

  {#if roots && !roots.length}
    <EmptyState icon={FolderTree} title="No music folder yet" text="Add your music folders in Settings first.">
      <a class="button primary" href={href('settings')}>Go to Settings</a>
    </EmptyState>
  {:else if !roots}
    <Loading {error} onretry={load} />
  {:else}
    <section class="ask">
      <h2>Where should your music live?</h2>
      <FolderPicker bind:value={target} />
      <p class="muted">A new folder is created and becomes one of your music folders.</p>

      <h2>How should it look inside?</h2>
      <div class="choices" role="radiogroup" aria-label="How it looks inside">
        <label class={{ on: layout === 'year' }}>
          <input type="radio" bind:group={layout} value="year" />
          <span class="tree" aria-hidden="true"><Folder size={18} /><i><Folder size={15} /> 2026</i><i><Folder size={15} /> 2025</i><i><Folder size={15} /> 2024</i></span>
          <span><strong>A folder for each year</strong><span class="muted">By when you got the file</span></span>
        </label>
        <label class={{ on: layout === 'single' }}>
          <input type="radio" bind:group={layout} value="single" />
          <span class="tree" aria-hidden="true"><Folder size={18} /><i class="file"></i><i class="file"></i><i class="file"></i></span>
          <span><strong>Everything together</strong><span class="muted">No folders inside. Cratewise finds songs for you</span></span>
        </label>
      </div>

      {#if roots.length > 1}
        <h2>Which folders should move there?</h2>
        <div class="from">
          {#each roots as r (r.id)}
            <label>
              <input type="checkbox" checked={!off.includes(r.id)} onchange={() => (off = off.includes(r.id) ? off.filter((x) => x !== r.id) : [...off, r.id])} />
              <span class="path">{r.path}</span> <span class="muted num">{count(r.track_count)}</span>
            </label>
          {/each}
        </div>
      {/if}

      {#if !plan && !moving && !result}
        {#if counts.duplicates}
          <p class="note"><TriangleAlert size={16} /> <span>{count(counts.duplicates)} songs are there more than once. <a href={href('duplicates')}>Clear the duplicates</a> first, then fewer files move.</span></p>
        {/if}
      {/if}
      <div class="go">
        <button class={['big', { primary: !plan }]} disabled={!target.trim() || planning || moving || off.length === roots.length} onclick={show}>{planning ? 'Looking…' : 'Show what would move'}</button>
        {#if !plan}<span class="muted">Nothing moves yet.</span>{/if}
      </div>
      {#if error}<p class="error" role="alert">{error}</p>{/if}
    </section>

    {#if moving}
      <section class="box" aria-live="polite">
        <h2>Moving your music…</h2>
        <progress max="100" value={job?.total ? pct : undefined} aria-label="Moving files"></progress>
        <p class="muted">{job?.total ? `${count(job.done)} of ${files(job.total)}` : (job?.message ?? 'Starting…')}. You can leave this page.</p>
      </section>
    {:else if result}
      <section class="box done" role="status">
        <CircleCheck size={40} strokeWidth={1.5} />
        <div>
          <h2>{result.failed ? 'Moved, with a few left behind' : 'All tidy'}</h2>
          <p>{files(result.done)} moved.{#if result.failed}{' '}{files(result.failed)} stayed where they were. <a href={href('history')}>History says why.</a>{/if}</p>
          {#if result.done}<p class="muted">In Rekordbox, choose File → Display All Missing Files → Relocate, and point it to the new folder.</p>{/if}
        </div>
        {#if batchId && result.done}<button onclick={() => (undoBatch(batchId!), (result = null), (jobId = null))}><Undo2 size={15} /> Undo</button>{/if}
      </section>
    {:else if plan}
      <section class="box">
        {#if plan.count}
          <h2>{files(plan.count)} would move</h2>
          <p class="muted">{bytes(plan.total_bytes)}, into {plan.folder}</p>
          <div class="picture">
            {@render side('Now', before, true)}
            <span class="arrow"><ArrowRight size={28} strokeWidth={1.5} /></span>
            {@render side('After', after, false)}
          </div>
          {#each plan.warnings as w (w)}<p class="note"><TriangleAlert size={16} /> <span>{w}</span></p>{/each}
          <p class="note"><TriangleAlert size={16} /> <span>Rekordbox remembers where files were. It shows them as missing until you point it to the new folder; you see how when it is done.</span></p>
          <p class="muted">Only music moves, nothing is overwritten. Covers and other files stay; folders that end up empty are removed.</p>
          <div class="go"><ProtectedNote /><button class="primary big" disabled={!!protection.on} onclick={move}>Move {files(plan.count)}…</button></div>
          <details>
            <summary>See every file</summary>
            <table class="plain">
              <thead><tr><th>From</th><th>To</th></tr></thead>
              <tbody>
                {#each plan.moves.slice(0, shown) as m (m.track_id)}
                  <tr><td>{m.src}</td><td>{inside(m.dst, plan.folder)}</td></tr>
                {/each}
              </tbody>
            </table>
            {#if plan.count > shown}<button onclick={() => (shown += STEP * 5)}>Show more ({count(plan.count - shown)} left)</button>{/if}
          </details>
        {:else}
          <h2>Nothing to move</h2>
          <p class="muted">Everything is in its place already.</p>
        {/if}
        {#if plan.skipped.length}
          <details>
            <summary>{files(plan.skipped.length)} can't be moved</summary>
            <ul>{#each plan.skipped.slice(0, 500) as s (s.track_id)}<li>{s.path} <span class="muted">{s.reason}</span></li>{/each}</ul>
          </details>
        {/if}
      </section>
    {/if}
  {/if}
</div>

<style>
  .ask,
  .box {
    max-width: 1000px;
  }
  .box {
    margin-top: var(--s-8);
    padding: var(--s-7);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  h2 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-4);
  }
  .ask h2:not(:first-child) {
    margin-top: var(--s-7);
  }
  .box p {
    margin: 0;
  }
  .choices {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-5);
  }
  .choices label {
    display: flex;
    align-items: center;
    gap: var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
    cursor: pointer;
  }
  .choices label:hover {
    background: var(--surface-2);
  }
  .choices label.on {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .choices strong,
  .choices strong + span {
    display: block;
  }
  .tree {
    display: grid;
    flex: none;
    width: 84px;
    color: var(--muted);
    font-size: var(--t-1);
    line-height: 1.3;
  }
  .tree i {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    margin-left: var(--s-6);
    font-style: normal;
  }
  .tree .file {
    width: 56px;
    height: 5px;
    margin-top: var(--s-4);
    border-radius: var(--radius-sm);
    background: var(--surface-4);
  }
  .from {
    display: grid;
  }
  .from label {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
  }
  .path {
    overflow-wrap: anywhere;
  }
  .note {
    display: flex;
    align-items: flex-start;
    gap: var(--s-4);
    margin: var(--s-6) 0;
  }
  .box .note {
    margin: var(--s-5) 0;
  }
  .note :global(svg) {
    flex: none;
    margin-top: var(--s-1);
    color: var(--warn);
  }
  .go {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin: var(--s-7) 0 0;
  }
  .done {
    display: flex;
    align-items: center;
    gap: var(--s-6);
  }
  .done > div {
    flex: 1;
  }
  .done h2 {
    margin: 0;
  }
  .done > :global(svg) {
    flex: none;
    color: var(--ok);
  }
  .picture {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    gap: var(--s-7);
    margin: var(--s-7) 0;
  }
  .arrow {
    align-self: center;
    color: var(--muted);
  }
  h3 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-3);
  }
  h3 span {
    font-weight: 400;
  }
  .side ul,
  details ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .side li {
    position: relative;
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: calc(var(--control) + 4px);
    padding-bottom: var(--s-2);
  }
  .side li :global(svg) {
    flex: none;
    color: var(--muted);
  }
  .side li i {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 4px;
    border-radius: var(--radius-sm);
    background: var(--wave-low);
  }
  .dir {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .num {
    font-variant-numeric: tabular-nums;
  }
  progress {
    width: 100%;
    margin-bottom: var(--s-4);
  }
  details {
    margin-top: var(--s-6);
  }
  summary {
    min-height: var(--control);
    align-content: center;
    cursor: pointer;
  }
  table {
    width: 100%;
    margin: var(--s-4) 0;
    table-layout: fixed;
  }
  td {
    overflow-wrap: anywhere;
  }
</style>
