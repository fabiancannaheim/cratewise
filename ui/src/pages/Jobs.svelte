<script lang="ts">
  // What Cratewise is doing and has done. What runs now is large, with its progress and a way
  // to stop it; what waits stands below; finished work is a diary by day.
  import { AudioLines, CircleAlert, CircleCheck, CircleSlash, Clock, Copy, Ellipsis, Pause, Play, RotateCcw, ScanSearch, X } from '@lucide/svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Menu, { below, type MenuItem } from '../components/Menu.svelte'
  import { usbSummary, type UsbResult } from '../lib/usb.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import { toast } from '../lib/toast.svelte'
  import { api, errorText, type Job, type JobError } from '../lib/api'
  import { dollars } from '../lib/ai'
  import { day, plural, time } from '../lib/format'
  import { ACTIVE, eta, jobState, JOB_LABELS } from '../lib/jobs.svelte'

  const FEW = 20
  let all = $state(false)
  let open = $state<number | null>(null)
  let errors = $state<{ items: JobError[]; total: number } | null>(null)

  const active = $derived(jobState.jobs.filter((j) => ACTIVE.includes(j.status)))
  // Files can be moved while an analysis runs: then two are under way.
  const now = $derived(active.filter((j) => j.status !== 'queued'))
  const waiting = $derived(active.filter((j) => j.status === 'queued').reverse())
  const past = $derived(jobState.jobs.filter((j) => !ACTIVE.includes(j.status)))
  const days = $derived.by(() => {
    const m = new Map<string, Job[]>()
    for (const j of all ? past : past.slice(0, FEW)) {
      const d = day(j.started_at ?? j.created_at)
      m.set(d, [...(m.get(d) ?? []), j])
    }
    return [...m]
  })
  const name = (j: Job) => (JOB_LABELS[j.kind] ?? j.kind) + (j.params.track_ids ? ' of chosen songs' : j.params.retry_failed ? ', once more' : '')

  async function look() {
    await start('scan')
    await start('analyze')
  }
  let menu = $state<{ x: number; y: number } | null>(null)
  const more: MenuItem[] = [
    { label: 'Only look for new files', icon: ScanSearch, onclick: () => start('scan') },
    { label: 'Only listen to new and changed songs', icon: AudioLines, onclick: () => start('analyze') },
    { label: 'Try failed songs again', icon: RotateCcw, onclick: () => start('analyze', { retry_failed: true }) },
    { label: 'Find duplicates', icon: Copy, onclick: () => start('find_duplicates') },
  ]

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
      return `${(n ?? 0).toLocaleString()} songs analyzed${s && n ? ` in ${Math.round(s / 60)} min` : ''}`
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
    if (job.kind === 'discogs') return `${((r.found as number | undefined) ?? 0).toLocaleString()} of ${((r.tracks as number | undefined) ?? 0).toLocaleString()} songs found`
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

  const STATUS: Record<string, { label: string; tone: string; icon: typeof CircleCheck }> = {
    completed: { label: 'Done', tone: 'tone-ok', icon: CircleCheck },
    failed: { label: 'Failed', tone: 'tone-bad', icon: CircleAlert },
    interrupted: { label: 'Interrupted', tone: 'tone-warn', icon: CircleAlert },
    cancelled: { label: 'Stopped', tone: 'tone-muted', icon: CircleSlash },
  }
</script>

{#if menu}<Menu {...menu} items={more} onclose={() => (menu = null)} />{/if}

<div class="page">
  <PageHeader title="Activity" subtitle="Work in the background. You can keep using Cratewise meanwhile.">
    <button class="icon" title="More to start" aria-label="More to start" aria-haspopup="menu" onclick={(e) => (menu = below(e))}><Ellipsis size={18} /></button>
    <button class={{ primary: !active.length }} onclick={look}><ScanSearch size={16} /> Look for new music</button>
  </PageHeader>

  {#each now as job (job.id)}
    <section class="now" aria-label="Running now">
      <div class="line">
        <h2>{name(job)}</h2>
        {#if job.status === 'running'}<button onclick={() => control(job, 'pause')}><Pause size={15} /> Pause</button>
        {:else}<button class="primary" onclick={() => control(job, 'resume')}><Play size={15} /> Resume</button>{/if}
        <button onclick={() => control(job, 'cancel')}><X size={15} /> Cancel</button>
      </div>
      <progress class="bar" max="1" value={job.total ? job.done / job.total : undefined} aria-label={name(job)}></progress>
      <div class="line muted">
        {#if job.total}<strong class="pct">{Math.floor((100 * job.done) / job.total)} %</strong> {job.done.toLocaleString()} of {job.total.toLocaleString()}{:else}{job.message ?? 'Starting…'}{/if}
        <span class="space"></span>
        {job.status === 'paused' ? 'Paused. It goes on where it stopped.' : eta(job)}
      </div>
    </section>
  {/each}
  {#if waiting.length}
    <section>
      <h2 class="day">Next</h2>
      <ul>
        {#each waiting as job (job.id)}
          <li><span class="mark tone-muted"><Clock size={18} /></span><strong>{name(job)}</strong><span class="muted sum">Starts when the work before it is done</span><button onclick={() => control(job, 'cancel')}>Cancel</button></li>
        {/each}
      </ul>
    </section>
  {/if}

  {#each days as [d, jobs] (d)}
    <section>
      <h2 class="day">{d}</h2>
      <ul>
        {#each jobs as job (job.id)}
          {@const st = STATUS[job.status] ?? STATUS.completed}
          <li>
            <span class={['mark', st.tone]} title={st.label}><st.icon size={18} /><span class="sr-only">{st.label}</span></span>
            <strong>{name(job)}</strong>
            <span class="sum">
              {#if job.status !== 'completed'}<span class={st.tone}>{st.label}.</span>{' '}{/if}<span class="muted">{summary(job)}</span>
              {#if job.errors}<button class="link" aria-expanded={open === job.id} onclick={() => toggle(job)}>{plural(job.errors, 'file')} with an error</button>{/if}
            </span>
            <span class="muted when" title="Took {duration(job)}">{duration(job)}<span class="clock">{time(job.started_at ?? job.created_at)}</span></span>
            {#if open === job.id}
              <div class="errors">
                {#if !errors}<span class="muted">Loading…</span>
                {:else}
                  <ul>
                    {#each errors.items as e (e.id)}
                      {@const cut = (e.path ?? '').search(/[^\\/]*$/)}
                      <li><strong title={e.path}>{(e.path ?? '').slice(cut)}</strong><span class="muted path">{(e.path ?? '').slice(0, cut)}</span><span class="tone-bad">{e.error}</span></li>
                    {/each}
                  </ul>
                  {#if errors.total > errors.items.length}<p class="muted">And {errors.total - errors.items.length} more.</p>{/if}
                  {#if job.kind === 'analyze'}<button onclick={() => start('analyze', { retry_failed: true })}><RotateCcw size={15} /> Try these again</button>{/if}
                {/if}
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </section>
  {:else}
    {#if !active.length}<EmptyState icon={AudioLines} title="Nothing done yet" text="Look for new music, and Cratewise reads your folders and listens to every song." />{/if}
  {/each}
  {#if past.length > FEW}<button class="more" onclick={() => (all = !all)}>{all ? 'Show fewer' : `Show older (${past.length - FEW})`}</button>{/if}
</div>

<style>
  .now {
    margin-bottom: var(--s-7);
    padding: var(--s-6) var(--s-7);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .line {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .now h2 {
    flex: 1;
    margin: 0;
    font-size: var(--t-5);
  }
  .bar {
    width: 100%;
    margin: var(--s-6) 0 var(--s-4);
  }
  .pct {
    color: var(--text);
    font-variant-numeric: tabular-nums;
  }
  .space {
    flex: 1;
  }
  .day {
    margin: var(--s-7) 0 var(--s-2);
    font-size: var(--t-3);
    color: var(--muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  section > ul > li {
    display: grid;
    grid-template-columns: 24px minmax(0, 14rem) minmax(0, 1fr) auto;
    gap: var(--s-2) var(--s-5);
    align-items: center;
    min-height: var(--row);
    padding: var(--s-3) 0;
    border-bottom: 1px solid var(--border);
  }
  .mark {
    display: grid;
    place-items: center;
  }
  .sum {
    overflow-wrap: anywhere;
  }
  .when {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .clock {
    display: inline-block;
    min-width: 5.5rem;
  }
  .errors {
    grid-column: 2 / -1;
    padding: var(--s-4) 0 var(--s-5);
  }
  .errors ul {
    max-height: 50vh;
    margin-bottom: var(--s-4);
    overflow: auto;
  }
  .errors li {
    display: grid;
    padding: var(--s-3) 0;
    overflow-wrap: anywhere;
  }
  .path {
    font-size: var(--t-2);
  }
  .more {
    margin-top: var(--s-6);
  }
</style>
