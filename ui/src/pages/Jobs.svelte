<script lang="ts">
  import { usbSummary, type UsbResult } from '../lib/usb.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import { toast } from '../lib/toast.svelte'
  import { api, errorText, type Job, type JobError } from '../lib/api'
  import { dollars } from '../lib/ai'
  import { date } from '../lib/format'
  import { ACTIVE, eta, jobState, JOB_LABELS } from '../lib/jobs.svelte'

  const FEW = 20
  let all = $state(false)
  let open = $state<number | null>(null)
  let errors = $state<{ items: JobError[]; total: number } | null>(null)

  const busy = $derived(jobState.jobs.some((j) => ACTIVE.includes(j.status)))

  async function start(kind: string, params: Record<string, unknown> = {}) {
    try {
      await api.post('/api/jobs', { kind, params })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function control(job: Job, action: 'pause' | 'resume' | 'cancel') {
    try {
      await api.post(`/api/jobs/${job.id}/${action}`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function toggle(job: Job) {
    if (open === job.id) {
      open = null
      return
    }
    open = job.id
    errors = null
    try {
      errors = await api.get(`/api/jobs/${job.id}/errors`, { limit: 500 })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  function summary(job: Job): string {
    const r = job.result
    if (!r) return job.message ?? ''
    if (job.kind === 'scan') {
      const parts = ['new', 'changed', 'moved', 'returned', 'now_missing']
        .filter((k) => typeof r[k] === 'number' && (r[k] as number) > 0)
        .map((k) => `${(r[k] as number).toLocaleString()} ${k.replace('now_', '')}`)
      return parts.length ? parts.join(', ') : 'no changes'
    }
    if (job.kind === 'switch')
      return `${(r.moved as number).toLocaleString()} carried over, ${(r.new as number).toLocaleString()} new, ${(r.left_behind as number).toLocaleString()} only in the old folder`
    if (job.kind === 'analyze') {
      const n = r.tracks_analyzed as number | undefined
      const s = r.seconds as number | undefined
      return `${(n ?? 0).toLocaleString()} tracks analyzed${s && n ? ` in ${Math.round(s / 60)} min` : ''}`
    }
    if (job.kind === 'find_duplicates') {
      const g = (r.groups as number | undefined) ?? 0
      return `${g.toLocaleString()} duplicate group${g === 1 ? '' : 's'}`
    }
    if (job.kind === 'find_issues') {
      const n = (r.open as number | undefined) ?? 0
      return `${n.toLocaleString()} open issue${n === 1 ? '' : 's'}`
    }
    if (job.kind === 'apply_actions' || job.kind === 'undo_actions') {
      const done = (r.done as number | undefined) ?? 0
      const failed = (r.failed as number | undefined) ?? 0
      return `${done.toLocaleString()} moved${failed ? `, ${failed.toLocaleString()} failed` : ''}`
    }
    if (job.kind === 'ai_facts') {
      const found = (r.suggestions as number | undefined) ?? 0
      const cost = `${found.toLocaleString()} suggestion${found === 1 ? '' : 's'} for ${dollars((r.usd as number | undefined) ?? 0)}`
      return r.stopped ? `${cost}. ${r.stopped}` : cost
    }
    if (job.kind === 'discogs') return `${((r.found as number | undefined) ?? 0).toLocaleString()} of ${((r.tracks as number | undefined) ?? 0).toLocaleString()} tracks found`
    if (job.kind === 'sound_models') return 'sound models ready'
    if (job.kind === 'usb_export') return usbSummary(r as unknown as UsbResult)
    if (job.kind === 'spotify_import') {
      const lists = (r.imported as { name: string; tracks: number }[] | undefined) ?? []
      const failed = (r.failed as number | undefined) ?? 0
      const names = lists.map((l) => `${l.name} (${l.tracks.toLocaleString()})`).join(', ')
      return `${names || 'nothing imported'}${failed ? `; ${failed} failed` : ''}`
    }
    return ''
  }

  function duration(job: Job): string {
    if (!job.started_at) return ''
    const end = job.finished_at ? new Date(job.finished_at).getTime() : Date.now()
    const s = Math.round((end - new Date(job.started_at).getTime()) / 1000)
    return s < 120 ? `${s} s` : `${Math.round(s / 60)} min`
  }

  const tone: Record<string, string> = {
    completed: 'tone-ok',
    failed: 'tone-bad',
    interrupted: 'tone-warn',
    cancelled: 'tone-muted',
  }

  const STATUS_LABELS: Record<string, string> = {
    queued: 'Waiting', running: 'Running', paused: 'Paused', completed: 'Done', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted',
  }
</script>

<div class="page">
  <PageHeader title="Jobs" subtitle="Scans and analyses run here in the background; you can keep working meanwhile." />
  <div class="buttons">
    <button class="primary" onclick={() => start('scan')}>Scan now</button>
    <button onclick={() => start('analyze')} title="New tracks, changed files and analyzers that got better"
      >Analyze new &amp; outdated</button
    >
    <button onclick={() => start('analyze', { retry_failed: true })}>Retry failed analyses</button>
    <button onclick={() => start('find_duplicates')}>Find duplicates</button>
    {#if busy}<span class="muted">Jobs run one after another; new ones wait in the queue (moving files doesn't wait for an analysis).</span>{/if}
  </div>

  <table class="plain">
    <thead>
      <tr><th>#</th><th>Job</th><th>Status</th><th>Progress</th><th>Result</th><th>Started</th><th>Took</th><th><span class="sr-only">Actions</span></th></tr>
    </thead>
    <tbody>
      {#each all ? jobState.jobs : jobState.jobs.slice(0, FEW) as job (job.id)}
        <tr>
          <td class="muted">{job.id}</td>
          <td>{JOB_LABELS[job.kind] ?? job.kind}{job.params.track_ids ? ' (selected tracks)' : ''}{job.params
              .retry_failed
              ? ' (retry)'
              : ''}</td>
          <td class={tone[job.status] ?? ''}>{STATUS_LABELS[job.status] ?? job.status}</td>
          <td class="progress-cell">
            {#if job.total && job.status === 'completed'}
              <span class="muted num">{job.done.toLocaleString()} {job.kind === 'scan' || job.kind === 'switch' ? 'files' : 'done'}</span>
            {:else if job.total}
              <div class="progress"><div style="width: {(100 * job.done) / job.total}%"></div></div>
              <span class="muted small">{job.done.toLocaleString()} / {job.total.toLocaleString()} {eta(job)}</span>
            {:else if ACTIVE.includes(job.status)}
              <span class="muted small">{job.message ?? 'waiting…'}</span>
            {/if}
          </td>
          <td>
            {summary(job)}
            {#if job.errors}
              <button class="link" onclick={() => toggle(job)}
                >{job.errors.toLocaleString()} error{job.errors === 1 ? '' : 's'}</button
              >
            {/if}
          </td>
          <td class="muted small">{date(job.started_at ?? job.created_at)}</td>
          <td class="muted small">{duration(job)}</td>
          <td class="ctl">
            {#if job.status === 'running'}
              <button class="small" onclick={() => control(job, 'pause')}>Pause</button>
            {:else if job.status === 'paused'}
              <button class="small" onclick={() => control(job, 'resume')}>Resume</button>
            {/if}
            {#if ACTIVE.includes(job.status)}
              <button class="small" onclick={() => control(job, 'cancel')}>Cancel</button>
            {/if}
          </td>
        </tr>
        {#if open === job.id}
          <tr>
            <td></td>
            <td colspan="7">
              {#if !errors}
                <span class="muted">Loading…</span>
              {:else}
                <div class="scroll">
                <table class="plain errors">
                  <tbody>
                    {#each errors.items as e (e.id)}
                      <tr>
                        <td class="mono path" title={e.path}>{e.path}</td>
                        <td class="muted">{e.analyzer ?? ''}</td>
                        <td class="error">{e.error}</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
                </div>
                {#if errors.total > errors.items.length}
                  <p class="muted">… and {errors.total - errors.items.length} more.</p>
                {/if}
                {#if job.kind === 'analyze'}
                  <button class="small" onclick={() => start('analyze', { retry_failed: true })}>Retry failed</button>
                {/if}
              {/if}
            </td>
          </tr>
        {/if}
      {:else}
        <tr><td colspan="8" class="muted">No jobs yet.</td></tr>
      {/each}
    </tbody>
  </table>
  {#if jobState.jobs.length > FEW}<button class="more" onclick={() => (all = !all)}>{all ? 'Show fewer' : `Show older ones (${jobState.jobs.length - FEW})`}</button>{/if}
  <p class="muted small">
    Pausing stops after the tracks in progress; resuming continues where it stopped. A cancelled or interrupted
    analysis keeps everything finished so far; “Analyze new &amp; outdated” picks up the rest.
  </p>
</div>

<style>
  .buttons {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    margin-bottom: var(--s-5);
  }
  .progress-cell {
    min-width: 180px;
  }
  .ctl {
    white-space: nowrap;
    text-align: right;
  }
  .scroll {
    max-height: 50vh;
    overflow: auto;
  }
  .more {
    margin-top: var(--s-4);
  }
  .errors td {
    padding: var(--s-1) var(--s-3);
  }
  .path {
    max-width: 480px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
