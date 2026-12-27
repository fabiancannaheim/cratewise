// What the three prototypes share: songs, player, questions with a real undo.
export type Song = {
  id: number; base: number; artist: string; title: string; mix: string | null; bpm: number; key: string; energy: number
  year: number | null; label: string | null; genre: string; ext: string; kbps: number | null; lossless: boolean; quality: string | null; dur: number; art: boolean
}
type Raw = Omit<Song, 'base'> & { points: number; wave: string }
const raw = (window as unknown as { DEMO: Raw[] }).DEMO
const byId = new Map(raw.map((r) => [r.id, r]))

export const opts = $state({ proto: 'a', page: 'review', density: 'comfortable', theme: 'dark', amount: 'normal' })

// ------------------------------------------------------------------ songs
let seed = 5
const rnd = () => ((seed = (seed * 48271) % 2147483647) / 2147483647)
const pick = <T,>(l: T[]) => l[Math.floor(rnd() * l.length)]
const W1 = ['Silent', 'Copper', 'Northern', 'Slow', 'Hollow', 'Velvet', 'Golden', 'Paper', 'Second', 'Distant', 'Amber', 'Hidden', 'Glass', 'Salt', 'Electric', 'Quiet']
const W2 = ['Harbour', 'Lanterns', 'Signal', 'Orbit', 'Garden', 'Rain', 'Mirror', 'Avenue', 'Letters', 'Bloom', 'Dunes', 'Horizon', 'Engine', 'Window', 'Parade', 'Tide']
const artists = [...new Set(raw.map((r) => r.artist))]
const MIX = [null, 'Extended Mix', 'Original Mix', 'Dub', 'Oru Benko Remix', 'Club Mix']
function make(n: number): Song[] {
  const out: Song[] = raw.slice(0, n).map(({ points: _p, wave: _w, ...r }) => ({ ...r, base: r.id }))
  while (out.length < n) {
    const { points: _p, wave: _w, ...r } = raw[Math.floor(rnd() * raw.length)]
    out.push({ ...r, base: r.id, id: 1000 + out.length, artist: pick(artists), title: `${pick(W1)} ${pick(W2)}`, mix: pick(MIX), year: 2004 + Math.floor(rnd() * 22), art: r.art && rnd() > 0.08 })
  }
  const odd: [number, Partial<Song>][] = [
    [4, { title: 'The Extraordinarily Long Title That Somebody Typed Into the Tag Including the Catalogue Number and the Year', artist: 'Björk Ólafsdóttir-Lindqvist, The Quiet Engine & Palmera Nord feat. Somebody Else Entirely' }],
    [7, { title: '夜明けのドライブ 🌅', artist: '山田 & Søren Ærø', art: false }],
  ]
  for (const [i, x] of odd) if (out[i]) Object.assign(out[i], x)
  return out
}
export const library = make(5000)
export const coverOf = (s: Song) => (s.art ? `media/${s.base}.jpg` : null)
export const name = (s: Song) => s.title + (s.mix && s.mix !== 'Original Mix' ? ` (${s.mix})` : '')
export const time = (x: number) => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, '0')}`
export const feel = (e: number) => (e < 0.25 ? 'Calm' : e < 0.5 ? 'Easy' : e < 0.75 ? 'Driving' : 'Intense')
export const plural = (n: number, w: string) => `${n.toLocaleString('en')} ${w}${n === 1 ? '' : 's'}`

const waves = new Map<number, { n: number; d: Uint8Array }>()
export function waveOf(base: number) {
  let w = waves.get(base)
  if (!w) {
    const r = byId.get(base)!
    const bin = atob(r.wave)
    waves.set(base, (w = { n: r.points, d: Uint8Array.from(bin, (c) => c.charCodeAt(0)) }))
  }
  return w
}

export function mixes(s: Song, n = 4): Song[] {
  const near = (a: string, b: string) => {
    const [x, y] = [parseInt(a), parseInt(b)]
    const d = Math.min((x - y + 12) % 12, (y - x + 12) % 12)
    return a.slice(-1) === b.slice(-1) ? d <= 1 : d === 0
  }
  const seen = new Set([s.base])
  return library
    .slice(0, 600)
    .filter((t) => Math.abs(t.bpm / s.bpm - 1) < 0.03 && near(t.key, s.key) && !seen.has(t.base) && seen.add(t.base))
    .slice(0, n)
}

// ------------------------------------------------------------------ player
export const player = $state<{ song: Song | null; playing: boolean; at: number }>({ song: null, playing: false, at: 0 })
const audio = new Audio()
audio.ontimeupdate = () => (player.at = audio.currentTime)
audio.onended = () => (player.playing = false)
export function load(s: Song, start = true) {
  if (player.song?.id !== s.id) {
    player.song = s
    audio.src = `media/${s.base}.ogg`
    // DJs judge a song by its middle, not by its intro.
    audio.currentTime = player.at = start ? s.dur * 0.3 : 0
  }
  if (start) audio.play().then(() => (player.playing = true), () => (player.playing = false))
}
export function toggle(s: Song | null = player.song) {
  if (!s) return
  if (player.song?.id === s.id && player.playing) {
    audio.pause()
    player.playing = false
  } else load(s)
}
export function seek(s: Song, share: number) {
  load(s)
  audio.currentTime = player.at = share * s.dur
}
export const skipBy = (d: number) => player.song && (audio.currentTime = player.at = Math.max(0, Math.min(player.song.dur - 1, audio.currentTime + d)))
/** Moving on while listening keeps the music going with the next song. */
export function follow(s: Song | undefined) {
  if (s && player.playing && player.song?.id !== s.id) load(s)
}

// ------------------------------------------------------------------ questions
export type Cand = { title: string; mix: string | null; dur: number; label: string; year: number; score: number }
export type Question = {
  id: number; kind: 'genre' | 'detail' | 'recording'; song: Song; group: string; why: string
  genre?: string; now?: string
  fields?: { label: string; now: string; next: string }[]
  cands?: Cand[]
}
export type Group = { key: string; kind: Question['kind']; title: string; ask: string; yes: string; why: string; items: Question[] }

function questions(amount: string): Question[] {
  if (amount === 'none') return []
  const out: Question[] = []
  const genres = Math.round(amount === 'many' ? 4700 : 640)
  const LABELS = ['Nachtgleis', 'Palmengarten', 'Low Orbit Recordings', 'Kiesel', 'Fourth Floor Audio']
  for (let i = 0; i < genres; i++) {
    const s = library[(i * 7 + 3) % library.length]
    if (!s.genre) continue
    out.push({ id: out.length, kind: 'genre', song: s, group: `g:${s.genre}`, genre: s.genre, now: pick(['Electronic', 'Electronic', 'Dance', 'No genre']), why: pick([`Sounds like the ${s.genre} you already have`, `Sounds like the ${s.genre} you already have`, 'Discogs says so for this release']) })
  }
  const KINDS: [string, string, (s: Song) => Question['fields'], number][] = [
    ['Label and year', 'your other copies', (s) => [{ label: 'Label', now: '', next: s.label ?? pick(LABELS) }, { label: 'Year', now: '', next: String(s.year ?? 2016) }], 84],
    ['Album', 'Discogs', (s) => [{ label: 'Album', now: '', next: `${s.title} EP` }], 71],
    ['Artist and title', 'the file name', (s) => [{ label: 'Artist', now: '', next: s.artist }, { label: 'Title', now: `track_${s.id}`, next: s.title }], 22],
    ['Year', 'Discogs', (s) => [{ label: 'Year', now: String((s.year ?? 2016) + 4), next: String(s.year ?? 2016) }], 37],
  ]
  const WHY: Record<string, string> = { 'your other copies': 'You have this song twice, and the other file knows it', Discogs: 'Discogs lists this release', 'the file name': 'The file name says so' }
  for (const [what, from, fields, n] of KINDS)
    for (let i = 0; i < n; i++) {
      const s = library[(i * 13 + n) % library.length]
      out.push({ id: out.length, kind: 'detail', song: s, group: `d:${what}|${from}`, fields: fields(s), why: WHY[from] })
    }
  for (let i = 0; i < 23; i++) {
    const s = library[(i * 11 + 1) % 80]
    const c = (mix: string | null, add: number, label: string, year: number, score: number): Cand => ({ title: s.title, mix, dur: s.dur + add, label, year, score })
    const y = s.year ?? 2014
    const l = s.label ?? LABELS[i % 5]
    out.push({ id: out.length, kind: 'recording', song: s, group: `r:${out.length}`, why: 'Several releases sound the same', cands: [c(s.mix, 0.2, l, y, 0.94), c(s.mix === 'Dub' ? 'Original Mix' : 'Dub', 11, l, y, 0.71), ...(i % 3 ? [c(s.mix, 1, 'Late Night Tales (compilation)', y + 3, 0.64)] : [])] })
  }
  return out
}

const ORDER = { genre: 0, detail: 1, recording: 2 }
export const review = $state<{ all: Question[]; answers: Record<number, string>; history: { ids: number[]; text: string }[] }>({ all: [], answers: {}, history: [] })
export function reset() {
  review.all = questions(opts.amount)
  review.answers = {}
  review.history = []
}
export const isOpen = (q: Question) => review.answers[q.id] === undefined
const reasons = (items: Question[]) => {
  const m = new Map<string, number>()
  for (const q of items) m.set(q.why, (m.get(q.why) ?? 0) + 1)
  const g = items[0].genre
  const says = (n: number, sound: boolean) => (sound ? `${n} sound like the ${g} you already have` : `${n} ${n === 1 ? 'is' : 'are'} ${g} on Discogs`)
  return m.size < 2 ? items[0].why : [...m.entries()].sort((a, b) => b[1] - a[1]).map(([w, n]) => says(n, w.startsWith('Sounds'))).join(', ')
}
export function groups(): Group[] {
  const m = new Map<string, Question[]>()
  for (const q of review.all) (m.get(q.group) ?? m.set(q.group, []).get(q.group)!).push(q)
  return [...m.entries()]
    .map(([key, items]): Group => {
      const kind = items[0].kind
      if (kind === 'genre') return { key, kind, items, title: items[0].genre!, ask: items.length > 1 ? `Are these ${items.length} songs ${items[0].genre}?` : `Is this ${items[0].genre}?`, yes: `Adds ${items[0].genre} to ${plural(items.length, 'song')}`, why: reasons(items) }
      if (kind === 'recording') return { key, kind, items, title: name(items[0].song), ask: 'Which recording is this?', yes: '', why: items[0].why }
      const [what, from] = key.slice(2).split('|')
      return { key, kind, items, title: `${what} from ${from}`, ask: `Use the ${what.toLowerCase()} from ${from}?`, yes: `Fills in ${what.toLowerCase()} for ${plural(items.length, 'song')}`, why: items[0].why }
    })
    .sort((a, b) => ORDER[a.kind] - ORDER[b.kind] || b.items.length - a.items.length)
}
export function answer(qs: Question[], value: string, text: string) {
  for (const q of qs) review.answers[q.id] = value
  review.history.push({ ids: qs.map((q) => q.id), text })
}
export function undo(): number[] {
  const h = review.history.pop()
  if (!h) return []
  for (const id of h.ids) delete review.answers[id]
  return h.ids
}
export const counts = () => {
  const c = { genre: 0, detail: 0, recording: 0 }
  for (const q of review.all) if (isOpen(q)) c[q.kind]++
  return c
}
export const minutes = (answers: number) => (answers < 8 ? 'about a minute' : `about ${Math.max(2, Math.round((answers * 9) / 60))} minutes`)
export const typing = (e: KeyboardEvent) => e.target instanceof HTMLInputElement || e.ctrlKey || e.altKey || e.metaKey
export const calm = matchMedia('(prefers-reduced-motion: reduce)')
export const ms = (n: number) => (calm.matches ? 0 : n)
