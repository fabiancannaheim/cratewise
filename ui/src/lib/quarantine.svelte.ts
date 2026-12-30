// Moving files to quarantine, from any page: ask the server for a plan (nothing moves),
// show it in one confirm dialog (QuarantineDialog, mounted once in App), then apply.

import { api, errorText, type Job, type Plan } from './api'
import { bytes, count } from './format'
import { jobState, whenJobDone } from './jobs.svelte'
import { player, stop } from './player.svelte'
import { route } from './router.svelte'
import { toast } from './toast.svelte'

type Stage = 'closed' | 'planning' | 'confirm' | 'moving' | 'done' | 'error'

export const quarantine = $state<{
  stage: Stage
  plan: Plan | null
  jobId: number | null
  error: string | null
  batchId: string | null
}>({ stage: 'closed', plan: null, jobId: null, error: null, batchId: null })

let afterDone: (() => void) | null = null

async function openPlan(request: () => Promise<Plan>, ondone?: () => void) {
  quarantine.stage = 'planning'
  quarantine.plan = null
  quarantine.jobId = null
  quarantine.error = null
  afterDone = ondone ?? null
  try {
    quarantine.plan = await request()
    quarantine.stage = 'confirm'
  } catch (e) {
    quarantine.error = errorText(e)
    quarantine.stage = 'error'
  }
}

/** Plan moving these tracks to quarantine and ask the user. */
export function quarantineTracks(trackIds: number[], ondone?: () => void): Promise<void> {
  return openPlan(() => api.post<Plan>('/api/actions/quarantine/plan', { track_ids: trackIds }), ondone)
}

/** Plan resolving duplicate groups (quarantine every copy except the keeper). */
export function resolveGroups(
  body: { group_ids?: number[]; kind?: string; min_confidence?: number },
  ondone?: () => void,
): Promise<void> {
  return openPlan(() => api.post<Plan>('/api/duplicates/plan', body), ondone)
}

/** Plan swapping in the better copy of these groups (M21). */
export function planUpgrades(groupIds: number[], ondone?: () => void): Promise<void> {
  return openPlan(() => api.post<Plan>('/api/upgrades/plan', { group_ids: groupIds }), ondone)
}

export async function confirmPlan(): Promise<void> {
  const plan = quarantine.plan
  if (!plan?.plan_id) return
  quarantine.stage = 'moving'
  // The browser keeps the loaded track's file open, and Windows won't move an open file.
  if (plan.moves.some((m) => m.track_id === player.track?.id)) stop()
  try {
    const res = await api.post<{ batch_id: string; job: Job }>('/api/actions/apply', { plan_id: plan.plan_id })
    quarantine.jobId = res.job.id
    quarantine.batchId = res.batch_id
  } catch (e) {
    quarantine.error = errorText(e)
    quarantine.stage = 'error'
  }
}

/** The apply job, live from the job stream. */
export function moveJob(): Job | undefined {
  return jobState.jobs.find((j) => j.id === quarantine.jobId)
}

export function finishIfDone(): void {
  const job = moveJob()
  if (quarantine.stage === 'moving' && job && !['queued', 'running', 'paused'].includes(job.status)) {
    afterDone?.()
    const r = job.result as { done?: number; failed?: number; bytes?: number; cues_left?: number } | null
    if (job.status === 'completed' && r && !r.failed && quarantine.batchId) {
      // All went well: no dialog to click away, just a message with Undo (U7).
      const batch = quarantine.batchId
      const n = r.done ?? 0
      quarantine.stage = 'closed'
      quarantine.plan = null
      toast(`Moved ${count(n)} file${n === 1 ? '' : 's'} (${bytes(r.bytes ?? 0)}) to quarantine.${r.cues_left ? ` The cues or beat grid of ${count(r.cues_left)} song${r.cues_left === 1 ? '' : 's'} could not move to the kept file: the two don’t line up.` : ''}`, {
        action: { label: 'Undo', run: () => void undoBatch(batch) },
        timeout: 12000,
      })
    } else quarantine.stage = 'done' // something went wrong: show the details
  }
}

/** Put every file of a batch back where it was (same as Undo in History). */
export async function undoBatch(batchId: string): Promise<void> {
  try {
    const res = await api.post<{ job: Job }>(`/api/actions/batches/${encodeURIComponent(batchId)}/undo`, {})
    toast('Putting the files back…', { tone: 'info' })
    whenJobDone(res.job.id, reportUndo)
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
  }
}

function reportUndo(job: Job): void {
  if (route.page === 'history') return // History reports it itself
  const r = job.result as { done?: number; failed?: number } | null
  if (job.status !== 'completed' || !r) toast(job.message ?? `Undo ${job.status}.`, { tone: 'error' })
  else if (r.failed)
    toast(`Put back ${count(r.done ?? 0)} file(s); ${count(r.failed)} couldn't be restored (see History).`, {
      tone: 'error',
      action: { label: 'History', run: () => (location.hash = '#/history') },
    })
  else toast(`Put back ${count(r.done ?? 0)} file${r.done === 1 ? '' : 's'} where they were.`)
}

export function closeDialog(): void {
  if (quarantine.stage === 'moving') return // keep it visible until the files are moved
  quarantine.stage = 'closed'
  quarantine.plan = null
}
