// Review (U9, D-063): what waits for the user, as questions. One answer often settles many
// songs. The page moves on at once; answers go to the server one after the other, and each
// comes back with a number to undo it with.
import { SvelteMap } from 'svelte/reactivity'
import { api, errorText } from './api'
import { counts } from './counts.svelte'
import { play, player, type Playing } from './player.svelte'
import { dismiss, toast } from './toast.svelte'
import { announceEdit } from './values'

export type Kind = 'genre' | 'detail' | 'recording'
export type Question = {
  key: string
  kind: Kind
  /** The songs still open. */
  ids: number[]
  // genre
  name?: string
  genre_id?: number
  /** Another source says something else: what the songs are called now. */
  other?: string | null
  why?: { source: string; raw_name: string | null; n: number }[]
  // detail
  source?: string
  /** fill: only empty details; change: replaces something; check: Cratewise couldn't confirm it */
  how?: 'fill' | 'change' | 'check'
  fields?: { label: string; n: number }[]
}
export type Detail = {
  id: number
  field: string
  label: string
  now: string | number | null
  value: string
  source: string
  source_ref: string | null
  confidence: number
  url: string | null
  quote: string | null
  ref_filename: string | null
}
export type Candidate = { mbid: string; title: string; artist: string; duration_s: number | null; score: number; diff_s: number | null }
export type Song = Playing & {
  filename: string
  genre_names: string | null
  album: string | null
  label: string | null
  year: number | null
  ext: string | null
  source?: string
  raw_name?: string | null
  values?: Detail[]
  reason?: string
  candidates?: Candidate[]
}

type Body = Record<string, unknown> & { kind: string }
type Done = {
  question: Question
  /** The songs this answer took off the list, and those that said yes. */
  ids: number[]
  yes: number[]
  later: boolean
  /** The answer's number on the server; null when nothing changed or it failed. */
  number: Promise<number | null>
}

const PORTION = 100

class Review {
  loaded = $state(false)
  error = $state<string | null>(null)
  questions = $state.raw<Question[]>([])
  /** Put off in this round; they come back on the start page. */
  later = $state.raw<Question[]>([])
  history = $state.raw<Done[]>([])
  /** The last answer from before this visit, still there to undo. */
  last = $state.raw<{ id: number; kind: Kind; songs: number; created_at: string } | null>(null)
  songs = new SvelteMap<string, Song>()

  #field: string | null = null
  #asked = new Set<string>()
  #line: Promise<unknown> = Promise.resolve()
  #toast = 0

  /** `field`: only the questions about this detail. */
  async load(field: string | null = null) {
    this.#field = field
    try {
      await this.#line
      const r = await api.get<{ questions: Question[]; last: Review['last'] }>('/api/review/questions', { field })
      if (this.#field !== field) return // asked for others meanwhile
      this.questions = r.questions
      this.last = r.last
      this.later = []
      this.history = []
      this.songs.clear()
      this.#asked.clear()
      this.error = null
    } catch (e) {
      this.error = errorText(e)
    } finally {
      this.loaded = true
    }
  }

  song(q: Question, id: number | undefined): Song | undefined {
    return id === undefined ? undefined : this.songs.get(`${q.key}|${id}`)
  }

  /** Make sure these songs of a question are here. Ones that need no answer any more go. */
  async need(q: Question, ids: number[], field: string | null = null) {
    const miss = ids.filter((id) => !this.#asked.has(`${q.key}|${id}`))
    for (const id of miss) this.#asked.add(`${q.key}|${id}`)
    for (let i = 0; i < miss.length; i += PORTION) {
      const part = miss.slice(i, i + PORTION)
      try {
        await this.#line // an answer on its way may settle some of them
        const got = await api.post<Song[]>('/api/review/items', { key: q.key, ids: part, field })
        for (const s of got) this.songs.set(`${q.key}|${s.id}`, s)
        const here = new Set(got.map((s) => s.id))
        this.#drop(q.key, part.filter((id) => !here.has(id)))
      } catch (e) {
        for (const id of part) this.#asked.delete(`${q.key}|${id}`)
        toast(errorText(e), { tone: 'error' })
        return
      }
    }
  }

  #drop(key: string, ids: number[]) {
    if (!ids.length) return
    const gone = new Set(ids)
    this.questions = this.questions
      .map((q) => (q.key === key ? { ...q, ids: q.ids.filter((id) => !gone.has(id)) } : q))
      .filter((q) => q.ids.length)
    this.#count()
  }

  #count() {
    counts.review = this.questions.length + this.later.length
  }

  #putBack(d: Done) {
    const back = new Set(d.ids)
    this.later = this.later
      .map((q) => (q.key === d.question.key ? { ...q, ids: q.ids.filter((id) => !back.has(id)) } : q))
      .filter((q) => q.ids.length)
    const rest = this.questions.filter((q) => q.key !== d.question.key)
    const now = this.questions.find((q) => q.key === d.question.key)
    const open = new Set([...(now?.ids ?? []), ...d.ids])
    this.questions = [{ ...d.question, ids: d.question.ids.filter((id) => open.has(id)) }, ...rest]
    this.#count()
  }

  /** Answer for some songs of a question. `body` null: later. */
  answer(q: Question, ids: number[], yes: number[], body: Body | null, text: string) {
    const d: Done = { question: q, ids, yes, later: !body, number: Promise.resolve(null) }
    if (body) {
      d.number = this.#send(async () => {
        try {
          const { answer } = await api.post<{ answer: number | null }>('/api/review/answer', body)
          // What is known about these songs may be out of date now, in other questions too.
          for (const key of [...this.songs.keys()])
            if (ids.includes(Number(key.split('|')[1])) && !key.startsWith(`${q.key}|`)) {
              this.songs.delete(key)
              this.#asked.delete(key)
            }
          announceEdit()
          return answer
        } catch (e) {
          this.history = this.history.filter((x) => x !== d)
          this.#putBack(d)
          toast(`That answer wasn’t saved: ${errorText(e)}`, { tone: 'error' })
          return null
        }
      })
    } else {
      const before = this.later.find((x) => x.key === q.key)?.ids ?? []
      this.later = [...this.later.filter((x) => x.key !== q.key), { ...q, ids: [...before, ...ids] }]
    }
    this.history = [...this.history, d]
    this.#drop(q.key, ids)
    this.#say(text)
  }

  #send<T>(run: () => Promise<T>): Promise<T> {
    const r = this.#line.then(run)
    this.#line = r.catch(() => {})
    return r
  }

  #say(text: string) {
    dismiss(this.#toast)
    this.#toast = toast(text, { action: { label: 'Undo', key: 'Z', run: () => void this.undo() } })
  }

  get canUndo() {
    return this.history.length > 0 || !!this.last
  }

  /** Take the latest answer back; without one from this visit, the last one before it. */
  async undo() {
    dismiss(this.#toast)
    const d = this.history.at(-1)
    if (!d) {
      const last = this.last
      if (!last) return
      this.last = null
      await this.#undoNumber(last.id)
      return void (await this.load(this.#field))
    }
    this.history = this.history.slice(0, -1)
    this.#putBack(d)
    await this.#undoNumber(d.number)
  }

  /** Takes its place in the line at once: an answer given right after it must not overtake it. */
  async #undoNumber(answer: number | Promise<number | null>) {
    await this.#send(async () => {
      try {
        const number = await answer
        if (number === null) return // nothing was changed
        const r = await api.post<{ skipped: number }>('/api/review/undo', { answer: number })
        announceEdit()
        this.#toast = toast(
          r.skipped ? `Taken back. ${r.skipped} ${r.skipped === 1 ? 'song has' : 'songs have'} changed since and stay as they are.` : 'Taken back.',
          { tone: 'info', timeout: 2500 },
        )
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
      }
    })
  }

  /** What was put off joins the others again. */
  bringBack() {
    if (!this.later.length) return
    const by = new Map(this.later.map((q) => [q.key, q]))
    const merged = this.questions.map((q) => {
      const l = by.get(q.key)
      by.delete(q.key)
      return l ? { ...q, ids: [...q.ids, ...l.ids] } : q
    })
    this.questions = [...merged, ...by.values()]
    this.later = []
    this.history = this.history.filter((d) => !d.later)
  }

  toFront(q: Question) {
    this.questions = [q, ...this.questions.filter((x) => x.key !== q.key)]
  }
}

export const review = new Review()

// ---------------------------------------------------------------------- listening

const START = 0.3 // a DJ judges a song by its middle, not by its intro

export function listen(s: Song) {
  play(s, { startAt: (s.duration_s ?? 0) * START, list: () => undefined })
}
/** Moving on while listening keeps the music going, with the next song. */
export function follow(s: Song | undefined) {
  if (s && (player.playing || player.loading) && player.track?.id !== s.id) listen(s)
}
export const playing = (s: Song | undefined) => !!s && player.playing && player.track?.id === s.id

// ---------------------------------------------------------------------- in words

const n0 = (n: number) => n.toLocaleString()
export const songs = (n: number) => `${n0(n)} ${n === 1 ? 'song' : 'songs'}`
export const songName = (s: Song) => (s.title ?? s.filename) + (s.mix ? ` (${s.mix})` : '')

const FROM: Record<string, string> = { copy: 'your other copies', discogs: 'Discogs', musicbrainz: 'MusicBrainz', llm: 'the web search' }
const from = (q: Question) => FROM[q.source ?? ''] ?? q.source ?? ''

function what(q: Question): string {
  const f = (q.fields ?? []).map((x) => (x.label === 'ISRC' ? x.label : x.label.toLowerCase().replace('no.', 'number')))
  if (!f.length || f.length > 3) return 'details'
  return f.length === 1 ? f[0] : `${f.slice(0, -1).join(', ')} and ${f.at(-1)}`
}

/** A short name for lists and messages. */
export function title(q: Question): string {
  if (q.other) return `${q.other} or ${q.name}`
  if (q.kind === 'genre') return q.name!
  if (q.kind === 'recording') return 'Recording'
  const w = what(q)
  return w[0].toUpperCase() + w.slice(1)
}

export function asks(q: Question, one: boolean): string {
  if (q.other) return `${q.other} or ${q.name}?`
  if (q.kind === 'genre') return one ? `Is this ${q.name}?` : `Are these ${songs(q.ids.length)} ${q.name}?`
  if (q.kind === 'recording') return 'Which recording is this?'
  if (q.how === 'check') return `Is this ${what(q)} right?`
  return q.how === 'change' ? `Change the ${what(q)} to what ${from(q)} ${q.source === 'copy' ? 'say' : 'says'}?` : `Fill in the ${what(q)} from ${from(q)}?`
}

const MANY: Record<string, (n: number, g: string) => string> = {
  copy: (n) => `${n0(n)} ${n === 1 ? 'has' : 'have'} another copy that is`,
  album: (n) => `${n0(n)} ${n === 1 ? 'is' : 'are'} from an album that is`,
  artist: (n) => `${n0(n)} ${n === 1 ? 'is' : 'are'} by artists who mostly make it`,
  label: (n) => `${n0(n)} came out on labels that mostly release it`,
  sound: (n, g) => `${n0(n)} ${n === 1 ? 'sounds' : 'sound'} like the ${g} you have`,
  model: (n) => `${n0(n)} ${n === 1 ? 'sounds' : 'sound'} like it`,
  tempo: (n) => `${n0(n)} ${n === 1 ? 'has' : 'have'} the tempo for it`,
}
const SINGLE: Record<string, (g: string) => string> = {
  copy: (g) => `Your other copy of it is ${g}`,
  album: (g) => `The rest of the album is ${g}`,
  artist: (g) => `This artist’s other songs are mostly ${g}`,
  label: (g) => `This label mostly releases ${g}`,
  sound: (g) => `It sounds like the ${g} you have`,
  model: (g) => `It sounds like ${g}`,
  tempo: (g) => `Its tempo fits ${g}`,
}
const reason = (source: string, raw: string | null | undefined) => (source === 'library' ? (raw ?? 'sound') : source)

/** The plain reason, for the whole question or for one song. */
export function because(q: Question, one: Song | null): string {
  if (q.other) return `${one || q.ids.length === 1 ? 'Your file says' : `For ${songs(q.ids.length)} your files say`} ${q.other}, Discogs says ${q.name}`
  if (q.kind === 'genre') {
    if (one) return SINGLE[reason(one.source ?? '', one.raw_name)]?.(q.name!) ?? `It could be ${q.name}`
    const why = q.why ?? []
    // The numbers are those of the whole question: only right while nothing is answered.
    const all = why.reduce((n, w) => n + w.n, 0) === q.ids.length
    const say = why.slice(0, 3).map((w) => MANY[reason(w.source, w.raw_name)]?.(w.n, q.name!))
    if (all && say.length === 1) return say[0].replace(/^\S+/, 'All')
    return all ? say.filter(Boolean).join(', ') : `They come close to the ${q.name} you have`
  }
  if (q.kind === 'recording') return one?.reason ?? 'Several recordings sound the same'
  if (q.how === 'check') return 'Found on the web, but not confirmed: the page doesn’t say it word for word'
  const base = q.source === 'copy' ? 'You have the same song in another file, and that one knows' : `${from(q)} lists ${one ? 'this release' : 'these releases'}`
  return q.how === 'change' ? `${base}. This replaces what is there now` : `${base}. Only empty details are filled`
}

/** How long the rest takes, roughly: nine seconds an answer. */
export const minutes = (answers: number) => (answers < 8 ? 'about a minute' : `about ${Math.max(2, Math.round((answers * 9) / 60))} minutes`)
