<script lang="ts">
  // Tidy folders (M23, D-053): gather the music in one main folder. First every move is shown,
  // then the user says yes, then a job moves; History (and the message here) undoes it.
  import { FolderTree, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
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
  /** How many files each new folder gets. */
  const perFolder = $derived.by(() => {
    const n = new Map<string, number>()
    for (const m of plan?.moves ?? []) {
      const rel = inside(m.dst, plan!.folder)
      const dir = rel.slice(0, Math.max(0, rel.search(/[\\/][^\\/]*$/)))
      n.set(dir, (n.get(dir) ?? 0) + 1)
    }
    return [...n].sort((a, b) => a[0].localeCompare(b[0]))
  })
</script>

<div class="page">
  <PageHeader title="Tidy folders" subtitle="Gather your music in one main folder. You see every move first, nothing is overwritten, and you can undo it." />

  {#if roots && !roots.length}
    <EmptyState icon={FolderTree} title="No music folder yet" text="Add your music folders in Settings first.">
      <a class="button primary" href={href('settings')}>Go to Settings</a>
    </EmptyState>
  {:else if roots}
    <section class="card">
      <h2>Main folder</h2>
      <FolderPicker bind:value={target} />
      <p class="muted">If it doesn't exist yet, it is created and becomes one of your music folders.</p>

      <h2>Inside it</h2>
      <div class="choices" role="radiogroup" aria-label="Inside it">
        <label><input type="radio" bind:group={layout} value="year" /> <span><strong>One folder per year</strong> <span class="muted">2024, 2025 … by when you got the file</span></span></label>
        <label><input type="radio" bind:group={layout} value="single" /> <span><strong>Everything together</strong> <span class="muted">no folders inside</span></span></label>
      </div>

      {#if roots.length > 1}
        <h2>Gather from</h2>
        <div class="choices">
          {#each roots as r (r.id)}
            <label>
              <input type="checkbox" checked={!off.includes(r.id)} onchange={() => (off = off.includes(r.id) ? off.filter((x) => x !== r.id) : [...off, r.id])} />
              <span class="mono path">{r.path}</span> <span class="muted num">{count(r.track_count)}</span>
            </label>
          {/each}
        </div>
      {/if}

      {#if counts.duplicates}
        <p class="note"><TriangleAlert size={14} /> <span>You still have {count(counts.duplicates)} songs more than once. <a href={href('duplicates')}>Clear the duplicates</a> first, then fewer files have to move.</span></p>
      {/if}
      <p class="note"><TriangleAlert size={14} /> <span>Rekordbox remembers where files were. After a move it shows them as missing until you point it to the new folder (File → Display All Missing Files → Relocate).</span></p>

      <div class="go">
        <button class={{ primary: !plan }} disabled={!target.trim() || planning || moving || off.length === roots.length} onclick={show}>{planning ? 'Looking…' : 'Show what would move'}</button>
        <span class="muted">Nothing moves yet.</span>
      </div>
      {#if error}<p class="error" role="alert">{error}</p>{/if}
    </section>

    {#if moving}
      <section class="card" aria-live="polite">
        <h2>Moving…</h2>
        <progress max="100" value={pct} aria-label="Moving files"></progress>
        <p class="muted">{job?.total ? `${count(job.done)} of ${files(job.total)}` : (job?.message ?? 'Starting…')}. You can leave this page.</p>
      </section>
    {:else if result}
      <section class="card" role="status">
        <h2>{result.failed ? 'Moved, with a few left behind' : 'All tidy'}</h2>
        <p>{files(result.done)} moved.{result.failed ? ` ${files(result.failed)} couldn't be moved and stayed where they were; ` : ''}{#if result.failed}<a href={href('history')}>History says why.</a>{/if}</p>
        {#if batchId && result.done}<button onclick={() => (undoBatch(batchId!), (result = null), (jobId = null))}>Undo</button>{/if}
      </section>
    {:else if plan}
      <section class="card">
        {#if plan.count}
          <h2>{files(plan.count)} would move ({bytes(plan.total_bytes)})</h2>
          <ul class="folders">
            {#each allFolders ? perFolder : perFolder.slice(0, 12) as [dir, n] (dir)}<li><span class="mono">{dir || plan.folder}</span> <span class="muted num">{count(n)}</span></li>{/each}
          </ul>
          {#if perFolder.length > 12}<button class="small" onclick={() => (allFolders = !allFolders)}>{allFolders ? 'Show fewer folders' : `Show all ${perFolder.length} folders`}</button>{/if}
          {#each plan.warnings as w (w)}<p class="note"><TriangleAlert size={14} /> <span>{w}</span></p>{/each}
          <p class="muted">Only music moves. Covers and other files stay; folders that end up empty are removed.</p>
          <div class="go"><button class="primary" onclick={move}>Move {files(plan.count)}…</button></div>
          <table class="plain">
            <thead><tr><th>From</th><th>To</th></tr></thead>
            <tbody>
              {#each plan.moves.slice(0, shown) as m (m.track_id)}
                <tr><td class="mono">{m.src}</td><td class="mono">{inside(m.dst, plan.folder)}</td></tr>
              {/each}
            </tbody>
          </table>
          {#if plan.count > shown}<button onclick={() => (shown += STEP * 5)}>Show more ({count(plan.count - shown)} left)</button>{/if}
        {:else}
          <h2>Nothing to move</h2>
          <p class="muted">Everything is in its place already.</p>
        {/if}
        {#if plan.skipped.length}
          <details>
            <summary>{files(plan.skipped.length)} can't be moved</summary>
            <ul>{#each plan.skipped.slice(0, 500) as s (s.track_id)}<li><span class="mono">{s.path}</span> <span class="muted">{s.reason}</span></li>{/each}</ul>
          </details>
        {/if}
      </section>
    {/if}
  {/if}
</div>

<style>
  .card {
    margin-bottom: var(--s-5);
  }
  h2 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-4);
  }
  * + h2 {
    margin-top: var(--s-6);
  }
  .choices {
    display: grid;
    gap: var(--s-3);
  }
  .choices label {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .note {
    display: flex;
    align-items: flex-start;
    gap: var(--s-3);
    margin: var(--s-5) 0 0;
  }
  .note :global(svg) {
    flex: none;
    color: var(--warn);
  }
  .go {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin: var(--s-6) 0 0;
  }
  .folders {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3) var(--s-6);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  progress {
    width: 100%;
  }
  table {
    width: 100%;
    margin: var(--s-6) 0 var(--s-4);
    table-layout: fixed;
  }
  td {
    overflow-wrap: anywhere;
  }
</style>
