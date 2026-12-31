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
