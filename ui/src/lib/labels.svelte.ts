// Mood, time of day, set role and own tags: the user's lists, and setting them on tracks.
import { api, errorText } from './api'
import { toast } from './toast.svelte'

export type Label = { id: number; name: string; rule: string | null; tracks: number; own: number }
export type LabelList = { key: 'mood' | 'time' | 'role' | 'own'; name: string; labels: Label[] }
export type TrackLabelList = { key: string; name: string; labels: { id: number; name: string; guess: boolean }[] }

export const labelState = $state<{ lists: LabelList[]; loaded: boolean }>({ lists: [], loaded: false })

export async function loadLabels(fresh = false): Promise<void> {
  if (labelState.loaded && !fresh) return
  labelState.loaded = true
  try {
    labelState.lists = await api.get<LabelList[]>('/api/labels')
  } catch (e) {
    labelState.loaded = false
    toast(errorText(e), { tone: 'error' })
  }
}

export const labelById = (id: number): Label | undefined => labelState.lists.flatMap((s) => s.labels).find((l) => l.id === id)

export async function setLabel(ids: number[], label: number, verdict: 'accepted' | 'rejected' | null): Promise<void> {
  try {
    await api.put('/api/tracks/labels', { track_ids: ids, label_id: label, verdict })
    window.dispatchEvent(new CustomEvent('cratewise:values-edited'))
    void loadLabels(true)
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
  }
}

type Verdict = 'accepted' | 'rejected' | null
const AT_ONCE = 5000 // as many as the server takes in one call

async function put(ids: number[], label: number, verdict: Verdict) {
  const before = { accepted: [] as number[], rejected: [] as number[] }
  for (let i = 0; i < ids.length; i += AT_ONCE) {
    const r = await api.put<{ before: typeof before }>('/api/tracks/labels', { track_ids: ids.slice(i, i + AT_ONCE), label_id: label, verdict })
    before.accepted.push(...r.before.accepted)
    before.rejected.push(...r.before.rejected)
  }
  return before
}

/** The list of the user's own tags, and one of them by name. */
export const ownTags = (): Label[] => labelState.lists.find((s) => s.key === 'own')?.labels ?? []
export async function ownTag(word: string): Promise<Label | undefined> {
  const name = word.trim().replace(/\s+/g, ' ')
  const known = () => ownTags().find((l) => l.name.toLowerCase() === name.toLowerCase())
  if (name && !known()) labelState.lists = await api.post<LabelList[]>('/api/labels', { list: 'own', name })
  return known()
}

/** One of the user's tags on (or off) many songs, with an undo that knows what was there before. */
export async function tagMany(ids: number[], tag: Label, on: boolean): Promise<boolean> {
  const changed = () => {
    window.dispatchEvent(new CustomEvent('cratewise:values-edited'))
    void loadLabels(true)
  }
  const songs = (n: number) => `${n.toLocaleString()} ${n === 1 ? 'song' : 'songs'}`
  try {
    const before = await put(ids, tag.id, on ? 'accepted' : null)
    changed()
    const had = new Set(before.accepted)
    const n = on ? ids.length - had.size : had.size
    if (!n) {
      toast(on ? `“${tag.name}” was on all of them already.` : `“${tag.name}” wasn't on any of them.`)
      return true
    }
    const undo = async () => {
      try {
        const denied = new Set(before.rejected)
        await put(ids.filter((i) => !had.has(i) && !denied.has(i)), tag.id, null)
        if (before.accepted.length) await put(before.accepted, tag.id, 'accepted')
        if (before.rejected.length) await put(before.rejected, tag.id, 'rejected')
        changed()
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
      }
    }
    toast(on ? `“${tag.name}” added to ${songs(n)}.` : `“${tag.name}” taken off ${songs(n)}.`, { action: { label: 'Undo', run: undo } })
    return true
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return false
  }
}

// Colour belongs to the built-in label (its rule), so renaming or moving keeps it.
const COLOR: Record<string, string> = {
  'mood:warm': 'series-2',
  'mood:dark': 'series-7',
  'mood:euphoric': 'series-5',
  'mood:melancholic': 'series-1',
  'mood:dreamy': 'time-4',
  'mood:hypnotic': 'series-3',
  'mood:groovy': 'series-4',
  'mood:uplifting': 'energy-3',
  'mood:tense': 'series-8',
  'time:morning': 'time-1',
  'time:day': 'time-2',
  'time:sunset': 'time-3',
  'time:evening': 'time-4',
  'time:night': 'time-5',
  'time:late night': 'time-6',
  'role:opener': 'energy-1',
  'role:warm up': 'energy-2',
  'role:build': 'energy-4',
  'role:peak': 'energy-5',
  'role:cool down': 'energy-3',
  'role:closing': 'energy-2',
}
export const labelColor = (l: { rule: string | null } | undefined): string => `var(--${COLOR[l?.rule ?? ''] ?? 'series-other'})`
