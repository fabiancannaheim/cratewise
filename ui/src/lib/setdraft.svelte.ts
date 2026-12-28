// The draft of a DJ set (M36). It lives here, so it is still there after a look at another page.
// Nothing is saved until "Use this" makes a playlist of it.
import { api, errorText, type MatchedFile, type OrderQuality } from './api'
import { toast } from './toast.svelte'

export type Shape = 'smooth' | 'build' | 'peak' | 'wind'
export type Source = 'playlist' | 'genre' | 'library'
export type SetSong = { track: MatchedFile; start_s: number; hard: ('key' | 'tempo')[] }
export type Why = 'unused' | 'ban' | 'copy' | 'tempo' | 'no_tempo' | 'short' | 'long'
type Drawn = { songs: SetSong[]; quality: OrderQuality | null; seconds: number }
type Built = Drawn & { enough: boolean; left_out: Partial<Record<Why, number>>; left_out_songs: (MatchedFile & { why: Why })[] }
export type Fit = MatchedFile & { hard_before: string[]; hard_after: string[] }

type Settings = { source: Source; source_id: number | null; minutes: number; per_song: number; bpm_min: number | null; bpm_max: number | null; shape: Shape }
type Moment = { songs: SetSong[]; quality: OrderQuality | null; seconds: number; keep: number[]; ban: number[] }

export const draft = $state<
  { settings: Settings; seed: number; keep: number[]; ban: number[]; built: Built | null; past: Moment[]; busy: boolean; error: string | null }
>({
  settings: { source: 'library', source_id: null, minutes: 90, per_song: 5, bpm_min: null, bpm_max: null, shape: 'peak' },
  seed: 0,
  keep: [],
  ban: [],
  built: null,
  past: [],
  busy: false,
  error: null,
})

export const ids = (): number[] => draft.built?.songs.map((s) => s.track.id) ?? []
export const wish = () => ({ ...draft.settings, ban: draft.ban, seed: draft.seed })
/** Something to choose from is chosen. */
export const ready = (): boolean => draft.settings.source === 'library' || draft.settings.source_id !== null

function remember(): void {
  const b = draft.built
  if (!b?.songs.length) return
  draft.past.push({ songs: b.songs, quality: b.quality, seconds: b.seconds, keep: [...draft.keep], ban: [...draft.ban] })
  if (draft.past.length > 50) draft.past.shift()
}

export function undo(): void {
  const was = draft.past.pop()
  if (!was || !draft.built) return
  turn++
  made.now = ''
  draft.busy = false
  const { keep, ban, ...drawn } = was
  Object.assign(draft, { keep, ban })
  Object.assign(draft.built, drawn)
}

let turn = 0
/** The settings the set was made with, and those one is being made with. If that one is overtaken
    by a change to the set, `now` is empty again and the page asks for it once more. */
const made = $state({ with: '', now: '' })
/** `rest`: every other song stays at its place, only the gaps are filled. */
export async function build(opts: { rest?: number[]; must?: number[]; past?: boolean; other?: boolean } = {}): Promise<void> {
  if (!ready()) return
  const mine = ++turn
  const stay = new Set(opts.rest ?? draft.keep)
  const keep = ids().flatMap((id, place) => (stay.has(id) ? [{ place, id }] : []))
  const body = { ...wish(), keep, must: opts.must ?? [], unlike: opts.other ? ids() : [], ...(opts.rest ? { places: ids().length } : {}) }
  const settings = (made.now = JSON.stringify($state.snapshot(draft.settings)))
  draft.busy = true
  try {
    const got = await api.post<Built>('/api/sets/build', body)
    if (mine !== turn) return
    if (opts.other && got.songs.map((s) => s.track.id).join() === ids().join()) toast('There is no other draft with these songs and settings. Let go of a song you kept, or change a setting.')
    else if (opts.past !== false) remember()
    draft.built = got
    draft.error = null
    Object.assign(made, { with: settings, now: '' })
  } catch (e) {
    if (mine !== turn) return
    draft.error = errorText(e)
  }
  draft.busy = false
}
/** After a setting was changed; not when the page is only opened again. */
export function settingsChanged(): boolean {
  const wanted = JSON.stringify($state.snapshot(draft.settings))
  return made.with !== wanted && made.now !== wanted
}

/** The songs in this order from now on; `chosen` is the user's own choice and stays. */
async function arrange(order: number[], chosen: number, added?: SetSong): Promise<void> {
  const mine = ++turn
  made.now = ''
  remember()
  draft.keep = [...new Set([...draft.keep, chosen])].filter((id) => order.includes(id))
  // The new order shows at once, so a second step right after it starts from there.
  const now = new Map(draft.built?.songs.map((s) => [s.track.id, s]))
  if (added) now.set(chosen, added)
  if (draft.built && order.every((id) => now.has(id))) draft.built.songs = order.map((id) => now.get(id)!)
  try {
    const got = await api.post<Drawn>('/api/sets/describe', { track_ids: order, per_song: draft.settings.per_song })
    if (mine !== turn || !draft.built) return
    Object.assign(draft.built, got)
  } catch (e) {
    if (mine !== turn) return
    undo()
    toast(errorText(e), { tone: 'error' })
  }
  draft.busy = false
}
export function move(from: number, to: number): Promise<void> {
  const order = ids()
  const [id] = order.splice(from, 1)
  order.splice(to, 0, id)
  return arrange(order, id)
}
export function take(place: number, track: MatchedFile, bridge: boolean): Promise<void> {
  const order = ids()
  order.splice(place, bridge ? 0 : 1, track.id)
  return arrange(order, track.id, { track, start_s: draft.built?.songs[place]?.start_s ?? 0, hard: [] })
}
export function toggleKeep(id: number): void {
  draft.keep = draft.keep.includes(id) ? draft.keep.filter((k) => k !== id) : [...draft.keep, id]
}
export async function never(id: number): Promise<void> {
  const rest = ids().filter((i) => i !== id && !draft.ban.includes(i))
  remember()
  draft.ban = [...draft.ban, id]
  draft.keep = draft.keep.filter((k) => k !== id)
  await build({ rest, past: false })
}
export async function putIn(id: number): Promise<void> {
  remember()
  draft.ban = draft.ban.filter((b) => b !== id)
  await build({ must: [id], past: false })
  if (ids().includes(id)) draft.keep = [...draft.keep, id]
}
export function another(): Promise<void> {
  draft.seed++
  return build({ other: true })
}
/** Start from another place: what was kept there says nothing here. */
export function from(source: Source, source_id: number | null): void {
  turn++
  made.now = ''
  Object.assign(draft.settings, { source, source_id })
  Object.assign(draft, { keep: [], ban: [], built: null, past: [], seed: 0, busy: false, error: null })
}
