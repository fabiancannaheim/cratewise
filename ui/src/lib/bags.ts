// Packing the music into a few record bags (D-132): the plan the user works on. Nothing is stored before "apply".
import type { Song } from './games'

export type Said = { source: string; raw: string }
export type DraftNode = {
  key: number // negative: new
  name: string
  new: boolean
  songs: number
  direct: number[] // the songs that are exactly this
  sources: Record<string, number>
  examples: Song[]
  parents: number[]
  usual: string[]
  own: boolean
  mother: boolean // one of the genres everybody names first (D-152)
  what: string | null
}
export type Word = { name: string; songs: number; to: number | null; said: Said[] }
export type Choice = { name: string; what: string; key: number | null; in: number[] }
export type Doubt = { word: string; songs: number; examples: Song[]; now: number[]; said: Said[]; choices: Choice[] }
export type Draft = {
  nodes: DraftNode[]
  levels: number[][]
  level: number
  bags: number[]
  total: number
  without: number
  small: Word[]
  unknown: Word[]
  left_out: { name: string; songs: number }[]
  questions: Doubt[]
  names: { name: string; what: string | null; in: number[] }[]
}

export type Genre = { key: number; name: string; parents: number[]; usual: string[]; direct: number[]; examples: Song[]; sources: Record<string, number>; added: boolean; mother: boolean; what: string | null }
export type Plan = { genres: Map<number, Genre>; bags: Set<number>; fixed: Map<number, boolean>; level: number }
export type Bag = { key: number; name: string; songs: Set<number>; inside: Genre[]; covers: Song[]; split: string[]; above: string | null; what: string | null; rest: boolean }

export function start(d: Draft): Plan {
  const genres = new Map(d.nodes.map((n) => [n.key, { key: n.key, name: n.name, parents: [...n.parents], usual: n.usual, direct: n.direct, examples: n.examples, sources: n.sources, added: false, mother: n.mother, what: n.what }]))
  // Packed before: start from those bags.
  return { genres, bags: new Set(d.bags.length ? d.bags : d.levels[d.level]), fixed: new Map(), level: d.bags.length ? -1 : d.level }
}
export const copy = (p: Plan): Plan => ({ genres: new Map([...p.genres].map(([k, g]) => [k, { ...g, parents: [...g.parents] }])), bags: new Set(p.bags), fixed: new Map(p.fixed), level: p.level })

/** Is `a` above `g`, or `g` itself? */
export function isAbove(p: Plan, a: number, g: number, seen = new Set<number>()): boolean {
  if (a === g) return true
  if (seen.has(g)) return false
  seen.add(g)
  return (p.genres.get(g)?.parents ?? []).some((x) => isAbove(p, a, x, seen))
}

/** The bags a genre lies in: the closest above it, or itself. Two when it is a kind of both. */
export function bagsOf(p: Plan, g: number): number[] {
  const out = new Set<number>()
  const walk = (x: number, seen: Set<number>) => {
    if (seen.has(x)) return
    seen.add(x)
    if (p.bags.has(x)) out.add(x)
    else for (const up of p.genres.get(x)?.parents ?? []) walk(up, seen)
  }
  walk(g, new Set())
  // "House" and "Electronic", which House is a kind of: then House is close enough.
  return [...out].filter((b) => ![...out].some((o) => o !== b && isAbove(p, b, o)))
}

export function packed(p: Plan): { bags: Bag[]; loose: Genre[] } {
  const bags = new Map([...p.bags].map((k) => [k, { key: k, name: p.genres.get(k)!.name, songs: new Set<number>(), inside: [] as Genre[], covers: [] as Song[], split: [] as string[], above: null as string | null, what: p.genres.get(k)!.what, rest: false }]))
  const loose: Genre[] = []
  for (const g of p.genres.values()) {
    const at = bagsOf(p, g.key)
    if (!at.length && (g.direct.length || g.added)) loose.push(g)
    for (const b of at) {
      const bag = bags.get(b)!
      g.direct.forEach((s) => bag.songs.add(s))
      // A wider genre without songs of its own says nothing to the user.
      if (g.key !== b && (g.direct.length || g.added)) bag.inside.push(g)
    }
  }
  for (const b of bags.values()) {
    b.inside.sort((x, y) => y.direct.length - x.direct.length || x.name.localeCompare(y.name))
    const seen = new Set<number>()
    for (const s of [p.genres.get(b.key)!, ...b.inside].flatMap((g) => g.examples.slice(0, 3)))
      if (!seen.has(s.id) && b.songs.has(s.id)) (seen.add(s.id), b.covers.push(s))
    b.covers.sort((x, y) => Number(!!y.has_artwork) - Number(!!x.has_artwork))
    const up = [...bags.values()].filter((o) => o !== b && isAbove(p, o.key, b.key))
    up.sort((x, y) => (isAbove(p, x.key, y.key) ? 1 : -1))
    b.above = up[0]?.name ?? null
    up.forEach((o) => o.split.push(b.name))
  }
  // What is left of a world, like "Electronic" without House and Techno.
  for (const b of bags.values()) b.rest = b.split.length > 0 && !p.genres.get(b.key)!.mother
  return {
    bags: [...bags.values()].sort((a, b) => Number(a.rest) - Number(b.rest) || b.songs.size - a.songs.size || a.name.localeCompare(b.name)),
    loose: loose.sort((a, b) => b.direct.length - a.direct.length),
  }
}

/** Put a genre into a bag, out of all others (or `also` into it). False: the bag is a part of the genre. */
export function put(p: Plan, g: number, into: number | null, also = false): boolean {
  if (into !== null && isAbove(p, g, into)) return false
  const x = p.genres.get(g)!
  x.parents = into === null ? [] : also ? [...x.parents.filter((o) => !isAbove(p, o, into)), into] : [into]
  if (!also) {
    p.bags.delete(g)
    p.fixed.set(g, false)
  }
  return true
}
export function setBag(p: Plan, g: number, on: boolean) {
  if (on) p.bags.add(g)
  else p.bags.delete(g)
  p.fixed.set(g, on)
}
/** Fewer or more bags. What the user decided stays. */
export function setLevel(p: Plan, d: Draft, level: number) {
  p.level = level
  p.bags = new Set(d.levels[level].filter((k) => p.fixed.get(k) !== false && p.genres.has(k)))
  p.fixed.forEach((on, k) => on && p.bags.add(k))
}
let next = -1e6
export function add(p: Plan, name: string, parents: number[], what: string | null = null): number {
  const key = next--
  p.genres.set(key, { key, name, parents: parents.filter((x) => p.genres.has(x)), usual: [], direct: [], examples: [], sources: {}, added: true, mother: !!what, what })
  return key
}
/** The genres in a bag as a tree: the finer ones under the closest wider one that is in it too. */
export function branches(p: Plan, b: Bag): { g: Genre; finer: Genre[] }[] {
  const within = (g: Genre, o: Genre) => o !== g && isAbove(p, o.key, g.key)
  const top = b.inside.filter((g) => !b.inside.some((o) => within(g, o)))
  const taken = new Set<number>()
  return top.map((g) => ({ g, finer: b.inside.filter((x) => within(x, g) && !taken.has(x.key) && taken.add(x.key)) }))
}
export const same = (a: string, b: string) => fold(a) === fold(b)
const fold = (s: string) => s.normalize('NFKC').toLowerCase().replace(/&/g, 'and').replace(/[\s\-_.,/]+/g, ' ').trim()

/** Which words mean which genre by now: null leaves one as it is. */
export type Meant = Map<string, string[] | null>
export function toSend(p: Plan, d: Draft, meant: Meant) {
  const words = d.small.flatMap((w) => w.said.map((s) => ({ ...s, to: w.to })))
  for (const q of d.questions) {
    const names = meant.get(q.word)
    if (names?.length !== 1) continue
    const c = q.choices.find((x) => x.name === names[0])!
    let to = [...p.genres.values()].find((g) => same(g.name, c.name))?.key ?? (c.key !== null && c.key > 0 ? c.key : null)
    to ??= add(p, c.name, c.in)
    for (const s of q.said) words.push({ ...s, to })
  }
  return {
    genres: [...p.genres.values()].map((g) => ({ key: g.key, name: g.name, parents: g.parents, bag: p.bags.has(g.key) })),
    words: words.filter((w) => w.to === null || w.to > 0 || p.genres.has(w.to)),
  }
}
