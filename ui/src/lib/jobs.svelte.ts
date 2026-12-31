// Live job list from the server (Server-Sent Events). One connection for the whole app.

import type { Job } from './api'

export const ACTIVE = ['queued', 'running', 'paused']

export const jobState = $state<{ jobs: Job[]; connected: boolean }>({
  jobs: [],
  connected: false,
})

type Listener = (finished: Job) => void
const onFinish: Listener[] = []
// Told as soon as their job is in the list as finished, also if that is the very first list.
const awaited = new Set<{ id: number; fn: Listener }>()

/** Call `fn` whenever a job finishes (e.g. to reload the track list after a scan). */
export function whenJobFinishes(fn: Listener): () => void {
  onFinish.push(fn)
  return () => {
    const i = onFinish.indexOf(fn)
    if (i >= 0) onFinish.splice(i, 1)
  }
}

/** Call `fn` once when this job has finished, also if that was before we knew its number:
 * a quick job can be done before the answer to "start it" arrives. */
export function whenJobDone(id: number, fn: Listener): () => void {
  const known = jobState.jobs.find((j) => j.id === id)
  if (known && !ACTIVE.includes(known.status)) {
    fn(known)
    return () => {}
  }
  const one = { id, fn }
  awaited.add(one)
  return () => void awaited.delete(one)
}

let source: EventSource | null = null

export function connectJobs(): void {
  if (source) return
  source = new EventSource('/api/jobs/stream')
  source.addEventListener('open', () => (jobState.connected = true))
  source.addEventListener('error', () => (jobState.connected = false))
  let first = true
  source.addEventListener('jobs', (ev) => {
    const next = (JSON.parse((ev as MessageEvent).data) as { jobs: Job[] }).jobs
    const before = new Map(jobState.jobs.map((j) => [j.id, j.status]))
    for (const j of next) {
      if (ACTIVE.includes(j.status)) continue
      const was = before.get(j.id)
      // Finished since the last update; quick jobs may never be seen running at all.
      const finished = was ? ACTIVE.includes(was) : !first
      if (finished) [...onFinish].forEach((fn) => fn(j))
    }
    first = false
    jobState.jobs = next
    jobState.connected = true
    for (const one of [...awaited]) {
      const j = next.find((x) => x.id === one.id)
      if (j && !ACTIVE.includes(j.status) && awaited.delete(one)) one.fn(j)
    }
  })
}

export function activeJob(): Job | undefined {
  return jobState.jobs.find((j) => j.status === 'running') ?? jobState.jobs.find((j) => ACTIVE.includes(j.status))
}

/** Rough time left, from progress so far. */
export function eta(job: Job): string {
  if (!job.started_at || !job.total || job.done <= 0 || job.status !== 'running') return ''
  const elapsed = (Date.now() - new Date(job.started_at).getTime()) / 1000
  const left = (elapsed / job.done) * (job.total - job.done)
  if (!Number.isFinite(left) || left < 0) return ''
  if (left < 90) return `${Math.round(left)} s left`
  if (left < 5400) return `${Math.round(left / 60)} min left`
  return `${(left / 3600).toFixed(1)} h left`
}

export const JOB_LABELS: Record<string, string> = {
  scan: 'Scan',
  samples: 'Read samples',
  switch: 'Switch music folder',
  analyze: 'Analysis',
  find_duplicates: 'Find duplicates',
  find_issues: 'Check for issues',
  spotify_import: 'Import from Spotify',
  apply_actions: 'Move files',
  undo_actions: 'Undo (put files back)',
  identify: 'Identify online',
  usb_export: 'Export to USB',
  sound_models: 'Download sound models',
  discogs: 'Look up in Discogs',
  genre_hints: 'Suggest genres',
  ai_facts: 'Ask AI about missing facts',
  answers_file: 'Take in your answers',
  friend_file: "Read a friend's library",
  rekordbox_read: 'Read a file from Rekordbox',
  rekordbox_import: 'Import from Rekordbox',
  friend_compare: "Compare with a friend's library",
}
