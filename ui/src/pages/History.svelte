<script lang="ts">
  // Everything Cratewise moved, newest first, each with its way back. The files that wait in
  // the quarantine folder are summed up at the top.
  import ProtectedNote from '../components/ProtectedNote.svelte'
  import { protection } from '../lib/protection.svelte'
  import Loading from '../components/Loading.svelte'
  import { Archive, ChevronRight, FolderOpen, FolderTree, History as HistoryIcon, Undo2 } from '@lucide/svelte'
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
    else if (r.failed) say(`Put back ${r.done} file(s); ${r.failed} couldn't be restored (open it to see why).`, true)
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

  /** What is left of it, in words. */
  function left(b: Batch): string {
    if (b.busy) return 'Under way'
    const parts = []
    if (b.applied && (b.undone || b.failed)) parts.push(`${f.count(b.applied)} ${b.action === 'tidy' ? 'moved' : 'in quarantine'}`)
    if (b.undone) parts.push(b.applied || b.failed ? `${f.count(b.undone)} put back` : 'All put back')
    return parts.join(', ')
  }
  const waiting = $derived(batches.filter((b) => kindOf(b) === 'quarantine').reduce((n, b) => n + b.applied, 0))
  const size = $derived(batches.reduce((n, b) => n + (kindOf(b) === 'quarantine' ? b.bytes_in_quarantine : 0), 0))

  const FILE_STATUS: Record<string, string> = {
    planned: 'waiting',
    moving: 'moving…',
    applied: 'in quarantine',
    failed: 'not moved',
    restoring: 'putting back…',
    undone: 'put back',
  }
</script>

{#if failed || !loaded}
  <div class="page"><PageHeader title="History" /><Loading error={failed} onretry={load} rows={6} /></div>
{:else}
<div class="page">
  <PageHeader title="History" subtitle="Every file Cratewise moved, and the way back." />

  {#if batches.length}
    <section class="box">
      <div>
        <strong class="big">{waiting ? `${f.plural(waiting, 'file')} in quarantine, ${f.bytes(size)}` : 'The quarantine is empty'}</strong>
        <p class="muted">Files you took out wait in one folder. Cratewise never deletes them: when you are sure, delete them there yourself to free the space.</p>
        <span class="muted path">{folder?.folder ?? ''}</span>
      </div>
      <button disabled={!folder?.exists} onclick={openFolder}><FolderOpen size={16} /> Open the folder</button>
    </section>

    <ProtectedNote />
    <div class="tabs" role="tablist" aria-label="What was done">
      {#each KINDS as k (k.id)}
        <button role="tab" aria-selected={kind === k.id} onclick={() => (kind = k.id)}>{k.label} <span class="muted num">{f.count(k.id ? batches.filter((b) => kindOf(b) === k.id).length : batches.length)}</span></button>
      {/each}
    </div>
    {#each months as [key, group], n (key)}
      <Section id="history.{key}" title={monthName(key)} count={group.length} start={n === 0 || batches.length <= 15}>
        <ul class="list">
          {#each group.slice(0, rows[key] ?? STEP) as b (b.batch_id)}
            {@const isOpen = open === b.batch_id}
            <li class={{ gone: !b.applied && !b.busy }}>
              <button class="what" aria-expanded={isOpen} onclick={() => toggle(b)}>
                <span class="icon-of">{#if b.action === 'tidy'}<FolderTree size={18} />{:else}<Archive size={18} />{/if}</span>
                <span class="text">
                  <strong>{b.label ?? b.action}</strong>
                  <span class="muted">{f.plural(b.files, 'file')}, {f.bytes(b.bytes)}{left(b) ? ` · ${left(b)}` : ''}{#if b.failed}{' '}· <span class="tone-warn">{f.count(b.failed)} not moved</span>{/if}</span>
                </span>
                <span class="muted when">{f.date(b.created_at)}</span>
                <span class={['chev', { isOpen }]}><ChevronRight size={16} /></span>
              </button>
              <span class="way">{#if b.applied && !b.busy}<button disabled={running || !!protection.on} onclick={() => undo(b)}><Undo2 size={15} /> Undo</button>{/if}</span>
              {#if isOpen}
                <ul class="files">
                  {#each files.slice(0, shown) as file (file.id)}
                    <li>
                      <div class="name">
                        <strong>{file.artist ?? 'Unknown artist'} – {file.title ?? 'No title'}{file.mix ? ` (${file.mix})` : ''}</strong>
                        <span class="muted path">{file.restored_path ?? file.src_path}</span>
                        {#if b.action === 'tidy' && file.status === 'applied'}<span class="muted path">to {file.dst_path}</span>{/if}
                        {#if file.error}<span class="tone-warn">{file.error}</span>{/if}
                      </div>
                      <span class="muted">{file.status === 'applied' && b.action === 'tidy' ? 'moved' : (FILE_STATUS[file.status] ?? file.status)}</span>
                      <span>{#if file.status === 'applied'}<button disabled={running || !!protection.on} onclick={() => undo(b, [file.id])}>Put back</button>{/if}</span>
                    </li>
                  {:else}<li class="muted">Loading…</li>{/each}
                </ul>
                {#if files.length > shown}<button class="more" onclick={() => (shown += STEP * 5)}>Show more ({f.count(files.length - shown)} left)</button>{/if}
              {/if}
            </li>
          {/each}
        </ul>
        {#if group.length > (rows[key] ?? STEP)}<button class="more" onclick={() => (rows[key] = (rows[key] ?? STEP) + STEP * 5)}>Show more ({f.count(group.length - (rows[key] ?? STEP))} left)</button>{/if}
      </Section>
    {:else}<p class="muted">Nothing of this kind yet.</p>{/each}
  {:else}
    <EmptyState icon={HistoryIcon} title="Nothing moved yet" text="Files you take out on Duplicates or Issues, or move on Folders, are listed here, and you can put them back at any time." />
  {/if}
</div>
{/if}

<style>
  .box {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-7);
    margin-bottom: var(--s-7);
    padding: var(--s-6) var(--s-7);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .big {
    font-size: var(--t-4);
  }
  .box p {
    max-width: 70ch;
    margin: var(--s-3) 0;
  }
  .path {
    font-size: var(--t-2);
    overflow-wrap: anywhere;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .list > li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 6.5rem;
    gap: 0 var(--s-5);
    align-items: center;
    border-bottom: 1px solid var(--border);
  }
  .what {
    justify-content: flex-start;
    gap: var(--s-5);
    min-height: calc(var(--row) + var(--s-5));
    padding: var(--s-3) var(--s-4);
    background: none;
    font-size: var(--t-3);
    font-weight: 400;
    text-align: left;
    white-space: normal;
  }
  .what:hover:not(:disabled) {
    background: var(--surface-2);
  }
  .icon-of {
    display: grid;
    color: var(--muted);
  }
  .text {
    flex: 1;
    display: grid;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .text > .muted,
  .when {
    font-size: var(--t-2);
  }
  .gone strong {
    color: var(--muted);
    font-weight: 400;
  }
  .chev {
    display: grid;
    color: var(--muted);
    transition: transform var(--fast) var(--ease);
  }
  .isOpen {
    transform: rotate(90deg);
  }
  .way {
    text-align: right;
  }
  .files,
  .list .more {
    grid-column: 1 / -1;
  }
  .files {
    margin: 0 0 var(--s-5) calc(var(--s-7) + var(--s-5));
  }
  .files li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 8rem 6.5rem;
    gap: var(--s-5);
    align-items: center;
    padding: var(--s-4) 0;
    border-top: 1px solid var(--border);
  }
  .files li > :last-child:not(.name) {
    text-align: right;
  }
  .name {
    display: grid;
  }
  .more {
    margin: var(--s-4) 0;
    justify-self: start;
  }
</style>
