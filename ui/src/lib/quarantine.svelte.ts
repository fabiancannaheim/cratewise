// Moving files to quarantine, from any page: ask the server for a plan (nothing moves),
// show it in one confirm dialog (QuarantineDialog, mounted once in App), then apply.

import { api, errorText, type Job, type Plan } from './api'
import { jobState } from './jobs.svelte'

type Stage = 'closed' | 'planning' | 'confirm' | 'moving' | 'done' | 'error'

export const quarantine = $state<{
  stage: Stage
  plan: Plan | null
  jobId: number | null
  error: string | null
}>({ stage: 'closed', plan: null, jobId: null, error: null })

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

export async function confirmPlan(): Promise<void> {
  const plan = quarantine.plan
  if (!plan?.plan_id) return
  quarantine.stage = 'moving'
  try {
    const res = await api.post<{ batch_id: string; job: Job }>('/api/actions/apply', { plan_id: plan.plan_id })
    quarantine.jobId = res.job.id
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
    quarantine.stage = 'done'
    afterDone?.()
  }
}

export function closeDialog(): void {
  if (quarantine.stage === 'moving') return // keep it visible until the files are moved
  quarantine.stage = 'closed'
  quarantine.plan = null
}
