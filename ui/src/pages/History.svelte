<script lang="ts">
  import Loading from '../components/Loading.svelte'
  import { History as HistoryIcon } from '@lucide/svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import { ask } from '../lib/ask.svelte'
  import Section from '../components/Section.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Batch, type BatchFile, type Job } from '../lib/api'
  import * as f from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'

  let batches = $state<Batch[]>([])
  let folder = $state<{ folder: string | null; exists: boolean } | null>(null)
  let open = $state<string | null>(null)
  let files = $state<BatchFile[]>([])
  let loaded = $state(false)
  let failed = $state<string | null>(null)
  const STEP = 100
  let shown = $state(STEP) // files of the open action
  let rows = $state<Record<string, number>>({}) // actions shown per month

  // One fold per month, the newest open; a filter by what was done.
  const KINDS = [
    { id: '', label: 'Everything' },
    { id: 'quarantine', label: 'Quarantined' },
    { id: 'tidy', label: 'Tidied' },
  ]
  let kind = $state('')
  const kindOf = (b: Batch) => (b.action === 'tidy' ? 'tidy' : 'quarantine')
  const months = $derived.by(() => {
    const m = new Map<string, Batch[]>()
    for (const b of batches) {
      if (kind && kindOf(b) !== kind) continue
      const day = new Date(b.created_at)
      const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}`
      m.set(key, [...(m.get(key) ?? []), b])
    }
    return [...m].sort((a, b) => b[0].localeCompare(a[0]))
  })
  const monthName = (key: string) =>
    new Date(`${key}-15T12:00:00`).toLocaleDateString('en', { month: 'long', year: 'numeric' })

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function load() {
    try {
      ;[batches, folder] = await Promise.all([
        api.get<Batch[]>('/api/actions/batches'),
        api.get<{ folder: string | null; exists: boolean }>('/api/actions/quarantine'),
      ])
      if (open) await loadFiles(open)
      failed = null
    } catch (e) {
      if (batches.length) say(errorText(e), true)
      else failed = errorText(e)
    } finally {
      loaded = true
    }
  }

  async function loadFiles(batchId: string) {
    const d = await api.get<Batch & { files: BatchFile[] }>(`/api/actions/batches/${encodeURIComponent(batchId)}`)
    files = d.files
  }

  onMount(() => {
    load()
    return whenJobFinishes((job) => {
      if (job.kind === 'apply_actions' || job.kind === 'undo_actions') {
        load()
        reportUndo(job)
      }
    })
  })

  function reportUndo(job: Job) {
    if (job.kind !== 'undo_actions') return
    const r = job.result as { done?: number; failed?: number } | null
    if (job.status !== 'completed' || !r) say(job.message ?? `Undo ${job.status}.`, true)
    else if (r.failed) say(`Put back ${r.done} file(s); ${r.failed} couldn't be restored (see below).`, true)
    else say(`Put back ${r.done} file${r.done === 1 ? '' : 's'} where ${r.done === 1 ? 'it was' : 'they were'}.`)
  }

  async function toggle(b: Batch) {
    if (open === b.batch_id) {
      open = null
      return
    }
    open = b.batch_id
    files = []
    shown = STEP
    try {
      await loadFiles(b.batch_id)
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function undo(b: Batch, actionIds?: number[]) {
    const what = actionIds ? 'this file' : `${b.applied} file${b.applied === 1 ? '' : 's'}`
    if (!actionIds && !(await ask({ title: `Put ${what} back?`, text: `${b.applied === 1 ? 'It returns' : 'They return'} to where ${b.applied === 1 ? 'it was' : 'they were'} before.`, action: 'Put back' }))) return
    try {
      await api.post(`/api/actions/batches/${encodeURIComponent(b.batch_id)}/undo`, actionIds ? { action_ids: actionIds } : {})
      say('Restoring: progress is shown on the left.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function openFolder() {
    try {
      await api.post('/api/actions/quarantine/open')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  const running = $derived(jobState.jobs.some((j) => ['apply_actions', 'undo_actions'].includes(j.kind) && ['queued', 'running'].includes(j.status)))

  function batchState(b: Batch): { text: string; tone: string } {
    if (b.busy) return { text: 'in progress', tone: 'tone-warn' }
    const parts = []
    if (b.applied) parts.push(`${b.applied} ${b.action === 'tidy' ? 'moved' : 'in quarantine'}`)
    if (b.undone) parts.push(`${b.undone} put back`)
    if (b.failed) parts.push(`${b.failed} failed`)
    return { text: parts.join(', '), tone: b.failed ? 'tone-warn' : b.applied ? '' : 'tone-muted' }
  }

  const FILE_STATUS: Record<string, string> = {
    planned: 'waiting',
    moving: 'moving…',
    applied: 'in quarantine',
    failed: 'not moved',
    restoring: 'putting back…',
    undone: 'put back',
  }
</script>

<div class="page">
  <PageHeader title="History" subtitle="Everything Cratewise moved, and the way back: every action can be undone." />

  <section class="card qfolder">
    <div>
      <strong>Quarantine folder</strong>
      <div class="mono small">{folder?.folder ?? 'Add a music folder first.'}</div>
      <p class="muted small">
        Removed files wait here, in one folder per action, with their original folders inside. To free disk space,
        delete folders in here yourself once you're sure. Cratewise never deletes anything.
      </p>
    </div>
    <button disabled={!folder?.exists} onclick={openFolder}>Open quarantine folder</button>
  </section>

  {#if batches.length}
  <div class="tabs" role="tablist" aria-label="What was done">
    {#each KINDS as k (k.id)}
      <button role="tab" aria-selected={kind === k.id} onclick={() => (kind = k.id)}>{k.label} <span class="muted num">{f.count(k.id ? batches.filter((b) => kindOf(b) === k.id).length : batches.length)}</span></button>
    {/each}
  </div>
  {#each months as [key, group], n (key)}
  <Section id="history.{key}" title={monthName(key)} count={group.length} start={n === 0 || batches.length <= 15}>
  <table class="plain">
    <thead>
      <tr><th>When</th><th>What</th><th>Files</th><th>Size</th><th>Status</th><th><span class="sr-only">Actions</span></th></tr>
    </thead>
    <tbody>
      {#each group.slice(0, rows[key] ?? STEP) as b (b.batch_id)}
        <tr>
          <td class="nowrap">{f.date(b.created_at)}</td>
          <td>
            <button class="link" onclick={() => toggle(b)}>{b.label ?? b.action}</button>
          </td>
          <td>{f.count(b.files)}</td>
          <td class="nowrap">{f.bytes(b.bytes)}</td>
          <td class={batchState(b).tone}>{batchState(b).text}</td>
          <td class="nowrap">
            {#if b.applied && !b.busy}
              <button class="small" disabled={running} onclick={() => undo(b)}>Undo</button>
            {/if}
          </td>
        </tr>
        {#if open === b.batch_id}
          <tr class="files">
            <td colspan="6">
              <div class="mono small muted">{b.folder ? `${b.folder} › ` : ''}{b.batch_id}</div>
              <table class="plain inner">
                <tbody>
                  {#each files.slice(0, shown) as file (file.id)}
                    <tr>
                      <td class="name">
                        <div>{file.artist ?? '?'} – {file.title ?? ''}{file.mix ? ` (${file.mix})` : ''}</div>
                        <div class="mono path" title={file.src_path}>{file.restored_path ?? file.src_path}</div>
                        {#if b.action === 'tidy' && file.status === 'applied'}<div class="mono path" title={file.dst_path}>→ {file.dst_path}</div>{/if}
                        {#if file.error}<div class="small tone-warn">{file.error}</div>{/if}
                      </td>
                      <td class="nowrap">{f.bytes(file.size_bytes)}</td>
                      <td class="nowrap">{file.status === 'applied' && b.action === 'tidy' ? 'moved' : (FILE_STATUS[file.status] ?? file.status)}</td>
                      <td class="nowrap">
                        {#if file.status === 'applied'}
                          <button class="small" disabled={running} onclick={() => undo(b, [file.id])}>Restore</button>
                        {/if}
                      </td>
                    </tr>
                  {:else}
                    <tr><td class="muted">Loading…</td></tr>
                  {/each}
                </tbody>
              </table>
              {#if files.length > shown}<button class="small more" onclick={() => (shown += STEP * 5)}>Show more ({f.count(files.length - shown)} left)</button>{/if}
            </td>
          </tr>
        {/if}
      {/each}
    </tbody>
  </table>
  {#if group.length > (rows[key] ?? STEP)}<button class="small more" onclick={() => (rows[key] = (rows[key] ?? STEP) + STEP * 5)}>Show more ({f.count(group.length - (rows[key] ?? STEP))} left)</button>{/if}
  </Section>
  {:else}<p class="muted">Nothing of this kind yet.</p>{/each}
  {:else if failed || !loaded}
    <Loading error={failed} onretry={load} />
  {:else}
    <EmptyState icon={HistoryIcon} title="Nothing moved yet" text="Files you remove on Duplicates or Issues, or tidy on Folders, are listed here, and you can put them back at any time." />
  {/if}
</div>

<style>
  .qfolder {
    display: flex;
    gap: var(--s-5);
    align-items: flex-start;
    justify-content: space-between;
    margin-bottom: var(--s-5);
  }
  .qfolder p {
    margin: var(--s-3) 0 0;
  }
  .more {
    margin-top: var(--s-3);
  }
  .nowrap {
    white-space: nowrap;
  }
  tr.files > td {
    background: var(--surface);
  }
  .inner {
    width: 100%;
    margin-top: var(--s-3);
  }
  .name {
    max-width: 640px;
  }
  .name > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .path {
    font-size: var(--t-2);
    color: var(--muted);
  }
</style>
