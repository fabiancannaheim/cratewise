// Where the facts about the songs come from, and how far each source got (D-133). One store for "Song info" and the
// setup guide, so both always say the same.
import type { AiStatus } from './ai'
import { api, errorText, type Root, type SpotifyStatus } from './api'
import { ACTIVE, jobState } from './jobs.svelte'
import { toast } from './toast.svelte'

type Online = { services: { name: string; label: string; enabled: boolean }[]; keys: Record<string, { set: 'store' | 'env' | null }>; identify: Record<string, number> }
type Sound = { installed: boolean; size_bytes: number; tracks_heard: number; tracks: number }
type Discogs = { dump: string | null; found: number; tracks: number }
type Bags = { songs: number; none: number; bags: number; listened: number; vague: { id: number; songs: number } | null }
/** Groove, bass, kick and structure: measured only when asked for, because it takes long. */
type Measured = { songs: number; done: number }

export const sources = $state<{ error: string | null; online: Online | null; sound: Sound | null; discogs: Discogs | null; ai: AiStatus | null; spotify: SpotifyStatus | null; bags: Bags | null; measured: Measured | null; roots: Root[] }>({
  error: null, online: null, sound: null, discogs: null, ai: null, spotify: null, bags: null, measured: null, roots: [],
})

export async function loadSources(): Promise<void> {
  try {
    const [online, sound, discogs, ai, spotify, bags, roots, measured] = await Promise.all([
      api.get<Online>('/api/online'), api.get<Sound>('/api/sound-models'), api.get<Discogs>('/api/discogs'), api.get<AiStatus>('/api/ai'),
      api.get<SpotifyStatus>('/api/spotify/status'), api.get<Bags>('/api/record-bags/status'), api.get<Root[]>('/api/roots'), api.get<Measured>('/api/tracks/parts'),
    ])
    Object.assign(sources, { online, sound, discogs, ai, spotify, bags, roots, measured, error: null })
  } catch (e) {
    sources.error = errorText(e)
  }
}

export const running = (kind: string) => jobState.jobs.find((j) => j.kind === kind && ACTIVE.includes(j.status))

export async function startJob(kind: string, params: Record<string, unknown> = {}): Promise<boolean> {
  try {
    await api.post('/api/jobs', { kind, params })
    return true
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return false
  }
}

const service = (name: string) => sources.online?.services.find((s) => s.name === name)?.enabled ?? false
/** What keeps the song lookup from starting. */
export function lookupNeeds(): 'switch' | 'keys' | null {
  if (!service('musicbrainz')) return 'switch'
  return service('acoustid') && Object.values(sources.online?.keys ?? {}).some((k) => !k.set) ? 'keys' : null
}
export const bySound = () => service('acoustid') && lookupNeeds() === null
export async function allowLookup(on: boolean): Promise<void> {
  try {
    await api.put('/api/settings', { online: { musicbrainz: on, coverart: on } })
    await loadSources()
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
  }
}

// ---- the setup guide
export const STEPS = ['folder', 'listen', 'lookup', 'playlists', 'genres'] as const
export type Step = (typeof STEPS)[number]
const KEY = 'cratewise.setup'
/** 'on': the user is in the guide. Someone who never started it isn't reminded of it. */
export const guide = $state<{ at: string | null }>({ at: localStorage.getItem(KEY) })
export function setGuide(v: 'on' | 'done'): void {
  guide.at = v
  localStorage.setItem(KEY, v)
}
export function stepDone(step: Step): boolean {
  const b = sources.bags
  if (step === 'folder') return sources.roots.length > 0
  if (step === 'listen') return !!b && b.songs > 0 && b.listened >= b.songs * 0.98 // a few files can't be read
  if (step === 'lookup') return !!sources.discogs?.dump || (sources.online?.identify.auto ?? 0) > 0
  if (step === 'playlists') return !!sources.spotify?.connected
  return !!b?.bags
}
