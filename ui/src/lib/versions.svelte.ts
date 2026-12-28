// Versions of an own track (S4). The choice lives here, so it is still there after a look at
// another page.
import { api, errorText } from './api'
import { duration } from './format'
import { num, type Numbers, type Result } from './reference.svelte'
import { ear, forget, start, stop, switchTo } from './together.svelte'
import { toast } from './toast.svelte'

export type Version = { path: string; name: string; folder: string; at: string }
export type Song = { key: string; title: string; notes: number; versions: Version[] }
export type Note = { id: number; song: string; version: string; at_ms: number; text: string; done: boolean }
type Piece = { from: number; to: number; shift: number }
type Moved = { kind: 'added' | 'removed' | 'replaced'; at: number; seconds: number; where: 'start' | 'end' | '' }
type Change = { band: 'bass' | 'mids' | 'highs'; from: number; to: number; db: number; whole: boolean }
type Drawn = Numbers & { drawn: number[] }
export type Compared = { new: Drawn; old: Drawn | null; sound: Omit<Result, 'mine' | 'refs'> | null; same: boolean; pieces: Piece[]; moved: Moved[]; changes: Change[] }

export const v = $state<{
  folder: string; songs: Song[] | null; more: boolean; listError: string | null
  key: string | null; a: Version | null; b: Version | null
  result: Compared | null; busy: boolean; done: number; error: string | null
  notes: Note[]; bpm: number | null
  /** The moment that is looked at, in seconds of the newer version. */
  at: number
}>({ folder: '', songs: null, more: false, listError: null, key: null, a: null, b: null, result: null, busy: false, done: 0, error: null, notes: [], bpm: null, at: 0 })

export const song = (): Song | null => v.songs?.find((s) => s.key === v.key) ?? null

let listing = 0
export async function list(folder: string): Promise<void> {
  const mine = ++listing
  if (folder !== v.folder) Object.assign(v, { songs: null, key: null })
  Object.assign(v, { folder, listError: null })
  try {
    const r = await api.get<{ songs: Song[]; more: boolean }>('/api/versions', { folder })
    if (mine === listing) Object.assign(v, r)
  } catch (e) {
    if (mine === listing) v.listError = errorText(e)
  }
}
export async function open(): Promise<void> {
  if (!v.folder) {
    const kept = (await api.get<Record<string, unknown>>('/api/ui-settings').catch(() => ({}) as Record<string, unknown>)).versions_folder
    if (typeof kept !== 'string' || v.folder) return
    v.folder = kept
  }
  await list(v.folder) // a new bounce may be there
}
export function setFolder(folder: string): void {
  api.put('/api/ui-settings/versions_folder', folder).catch(() => {}) // only saves choosing it again
  choose(null)
  void list(folder)
}
export function choose(s: Song | null): void {
  v.key = s?.key ?? null
  v.notes = []
  if (s) void loadNotes(s.key)
  pair(s?.versions[0] ?? null, s?.versions[1] ?? null)
}
async function loadNotes(key: string): Promise<void> {
  try {
    const notes = await api.get<Note[]>('/api/versions/notes', { song: key })
    if (v.key === key) v.notes = notes
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
  }
}

let turn = 0
export async function pair(a: Version | null, b: Version | null): Promise<void> {
  const mine = ++turn
  stop()
  forget()
  Object.assign(v, { a, b, result: null, error: null, busy: !!a, done: 0, bpm: null, at: 0 })
  ear.heard = 0
  if (!a) return
  try {
    for (const x of b ? [a, b] : [a]) {
      await api.post('/api/versions/measure', { new: x.path })
      if (mine !== turn) return
      v.done++
    }
    const result = await api.post<Compared>('/api/versions/compare', { new: a.path, old: b?.path ?? null })
    if (mine !== turn) return
    v.result = result
    v.at = result.new.excerpt.start_s
    // Only to say "8 bars" instead of seconds: nobody waits for it.
    api.post<{ bpm: number | null }>('/api/reference/arrangement', { path: a.path }).then((r) => mine === turn && (v.bpm = r.bpm), () => {})
  } catch (e) {
    if (mine !== turn) return
    v.error = errorText(e)
  }
  v.busy = false
}

/** The same moment in the older version. In a new part: where it would go on. */
export function inOld(r: Compared, s: number): number {
  let shift = r.pieces[0]?.shift ?? 0
  for (const p of r.pieces) if (p.from <= s) shift = p.shift
  return s - shift
}
export function inNew(r: Compared, s: number): number {
  const p = r.pieces.find((p) => s >= p.from - p.shift && s < p.to - p.shift)
  return s + (p?.shift ?? 0)
}

/** Both from this moment on, equally loud. */
export async function hearAt(s: number, which = ear.heard): Promise<void> {
  const r = v.result
  if (!r || !v.a) return
  const most = (n: Numbers) => Math.max(0, n.seconds - 2)
  s = Math.max(0, Math.min(s, most(r.new)))
  v.at = s
  const both = r.old && v.b ? [r.new.lufs, r.old.lufs] : [r.new.lufs]
  const level = both.map((l) => 10 ** ((Math.min(...both) - l) / 20))
  ear.heard = both.length > which ? which : 0
  const pieces = [{ source: { path: v.a.path }, start_s: s, level: level[0] }]
  if (r.old && v.b) pieces.push({ source: { path: v.b.path }, start_s: Math.max(0, Math.min(inOld(r, s), most(r.old))), level: level[1] })
  await start(pieces)
}
export function hear(which: number): void {
  if (ear.playing) switchTo(which)
  else if (ear.loading) ear.heard = which
  else void hearAt(v.at, which)
}

// -------------------------------------------------------------------- notes

function count(): void {
  const s = song()
  if (s) s.notes = v.notes.filter((n) => !n.done).length
}
export async function addNote(n: Omit<Note, 'id'>): Promise<boolean> {
  try {
    const notes = await api.post<Note[]>('/api/versions/notes', { song: n.song, version: n.version, at_ms: n.at_ms, text: n.text, done: n.done })
    if (v.key === n.song) v.notes = notes
    count()
    return true
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return false
  }
}
export async function tick(n: Note): Promise<void> {
  n.done = !n.done
  count()
  try {
    await api.patch(`/api/versions/notes/${n.id}`, { done: n.done })
  } catch (e) {
    n.done = !n.done
    count()
    toast(errorText(e), { tone: 'error' })
  }
}
export async function dropNote(n: Note): Promise<void> {
  const was = $state.snapshot(n)
  v.notes = v.notes.filter((x) => x.id !== n.id)
  count()
  try {
    await api.del(`/api/versions/notes/${was.id}`)
    toast('Note removed', { action: { label: 'Undo', run: () => void addNote(was) } })
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    void loadNotes(was.song)
  }
}
export const noteAt = (r: Compared, n: Note): number => (n.version === v.b?.name && n.version !== v.a?.name ? inNew(r, n.at_ms / 1000) : n.at_ms / 1000)

// ----------------------------------------------------------------- in words

const BAND = { bass: 'Bass', mids: 'Mids', highs: 'Highs' }
export type Said = { at: number; when: string; text: string }
/** 15.0 seconds are easier to find in a project as "8 bars". */
export function long(seconds: number, bpm: number | null): string {
  const bars = bpm ? (seconds * bpm) / 240 : 0
  const s = `${num(seconds)} seconds`
  return bars > 0.9 && Math.abs(bars - Math.round(bars)) < 0.06 ? `${Math.round(bars)} bar${Math.round(bars) === 1 ? '' : 's'} (${s})` : s
}
export function said(r: Compared, bpm: number | null): Said[] {
  const out: Said[] = r.moved.map((m) => {
    const it = long(m.seconds, bpm)
    const where = m.where === 'start' ? ' at the start' : m.where === 'end' ? ' at the end' : ''
    const text = m.where === 'start' && m.seconds < 1 ? `Starts ${Math.round(m.seconds * 1000)} ms ${m.kind === 'added' ? 'later' : 'earlier'}` : m.kind === 'added' ? `${it} added${where}` : m.kind === 'removed' ? `${it} taken out${where}` : `${it} are different${where}`
    return { at: m.at, when: duration(m.at), text }
  })
  for (const c of r.changes) {
    const by = `${num(Math.abs(c.db))} dB ${c.db > 0 ? 'louder' : 'quieter'}`
    out.push({ at: c.from, when: c.whole ? 'Throughout' : `${duration(c.from)} to ${duration(c.to)}`, text: `${BAND[c.band]} ${by}` })
  }
  return out.sort((a, b) => a.at - b.at)
}
