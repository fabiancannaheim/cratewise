// Where everything lies on the new genre maps (PLAN_GENRE_MAGIC 7). Genres form the tree: balls in balls (or circles in
// circles), as big as they have songs. Genres that share songs lie side by side and reach into each other. A song is one
// light: in its genre, the typical ones in the middle, or between its two genres where it belongs.
import { packEnclose, packSiblings } from 'd3-hierarchy'
import type { GenreNode, GenreTree } from '../genres.svelte'

export type Song = { id: number; genres: number[]; shares: number[]; own: boolean; energy: number | null; sx: number | null; sy: number | null; artist: string; title: string; art: boolean }
/** As it comes from the API: id, genres, shares, own word, energy, place by sound (x, y), artist, title, artwork. */
export type SongRow = [number, number[], number[], boolean, number | null, number | null, number | null, string, string, boolean]
export type V3 = [number, number, number]
export type Ball = { id: number; name: string; at: V3; r: number; depth: number; songs: number; kids: number[]; parent: number }
/** Two genres with songs between them. `near`: they touch, so the songs lie on the way. Otherwise only a thread. */
export type Bridge = { a: number; b: number; songs: number; near: boolean }
export type Map3 = { balls: Map<number, Ball>; bridges: Bridge[]; at: Float32Array; size: number }
/** Songs without a genre. */
export const LOOSE = 0

const GOLDEN = Math.PI * (3 - Math.sqrt(5))
const add = (a: V3, b: V3, k = 1): V3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k]
const dist = (a: V3, b: V3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
const chance = (id: number, k: number) => {
  const v = Math.sin(id * (12.9898 + k * 4.1414)) * 43758.5453
  return v - Math.floor(v)
}
const pair = (a: number, b: number) => (a < b ? `${a}-${b}` : `${b}-${a}`)

type Knot = { id: number; r: number; at: V3; kids: Knot[] }

/** `deep`: in three directions instead of two. `was`: an earlier map; what was there stays about where it was. */
export function lay(tree: GenreTree, songs: Song[], deep: boolean, was?: Map<number, Ball>): Map3 {
  const byId = new Map<number, GenreNode>(tree.nodes.map((n) => [n.id, n]))
  // How much music each genre holds by itself, and what lies between two.
  const own = new Map<number, number>()
  const between = new Map<string, number>()
  for (const s of songs) {
    if (!s.genres.length) own.set(LOOSE, (own.get(LOOSE) ?? 0) + 1)
    s.genres.forEach((g, i) => own.set(g, (own.get(g) ?? 0) + s.shares[i]))
    if (s.genres.length > 1) between.set(pair(s.genres[0], s.genres[1]), (between.get(pair(s.genres[0], s.genres[1])) ?? 0) + 1)
  }
  const power = deep ? 1 / 3 : 1 / 2
  const radius = (n: number) => Math.max(n, 0.6) ** power * (deep ? 1.45 : 1)

  // A genre with two parents lies in the one with more songs to its other children: once, not twice.
  const home = new Map<number, number>()
  const linkTo = (g: number, parent: number) => {
    let n = 0
    for (const c of byId.get(parent)?.children ?? []) n += between.get(pair(g, c)) ?? 0
    return n + (between.get(pair(g, parent)) ?? 0) + 1 / (2 + (byId.get(parent)?.tracks ?? 0))
  }
  for (const n of tree.nodes) if (n.parents.length) home.set(n.id, [...n.parents].sort((a, b) => linkTo(n.id, b) - linkTo(n.id, a) || a - b)[0])
  const kidsOf = new Map<number, number[]>()
  for (const [c, p] of home) kidsOf.set(p, [...(kidsOf.get(p) ?? []), c])
  const inside = new Map<number, Set<number>>()
  const collect = (g: number, seen = new Set<number>()): Set<number> => {
    if (seen.has(g)) return new Set()
    seen.add(g)
    const all = new Set([g])
    for (const c of kidsOf.get(g) ?? []) for (const x of collect(c, seen)) all.add(x)
    inside.set(g, all)
    return all
  }
  const roots = tree.nodes.filter((n) => !n.parents.length).map((n) => n.id)
  roots.forEach((r) => collect(r))
  const shared = (a: number, b: number) => {
    let n = 0
    const [A, B] = [inside.get(a) ?? new Set([a]), inside.get(b) ?? new Set([b])]
    for (const [k, v] of between) {
      const [x, y] = k.split('-').map(Number)
      if ((A.has(x) && B.has(y)) || (A.has(y) && B.has(x))) n += v
    }
    return n
  }
  const music = (g: number) => [...(inside.get(g) ?? [g])].reduce((n, x) => n + (own.get(x) ?? 0), 0)

  function settle(kids: Knot[], ids: number[], parent: number) {
    // Side by side also with depth: seen from the front no genre hides another.
    const c = kids.map((k) => ({ r: k.r * 1.04, x: 0, y: 0 }))
    packSiblings(c)
    kids.forEach((k, i) => (k.at = [c[i].x, c[i].y, 0]))
    if (kids.length < 2) return
    const home = parent < 0 ? undefined : was?.get(parent)
    if (was?.size && (home || parent < 0)) {
      const wide = Math.sqrt(kids.reduce((n, k) => n + k.r ** 2, 0))
      for (const k of kids) {
        const o = was.get(k.id)
        const t = chance(k.id, 10) * 2 * Math.PI
        // A new one comes in from the edge.
        k.at = o?.parent === parent ? [o.at[0] - (home?.at[0] ?? 0), o.at[1] - (home?.at[1] ?? 0), 0] : [Math.cos(t) * wide, Math.sin(t) * wide, 0]
      }
    }
    const links = kids.map((_, i) => kids.map((__, j) => (i < j && ids[i] > 0 && ids[j] > 0 ? shared(ids[i], ids[j]) : 0)))
    for (let step = 0; step < 260; step++) {
      const heat = 1 - step / 300
      for (let i = 0; i < kids.length; i++)
        for (let j = i + 1; j < kids.length; j++) {
          const [a, b] = [kids[i], kids[j]]
          const n = links[i][j]
          const small = Math.min(a.r, b.r)
          // How far two genres reach into each other: by the part of the smaller one that is shared.
          const part = n ? Math.min(1, n / Math.max(4, small ** (1 / power))) : 0
          const rest = a.r + b.r + (n ? -small * (0.12 + 0.75 * Math.sqrt(part)) : small * 0.1)
          const d = dist(a.at, b.at) || 1e-3
          const off = d - rest
          const k = (off > 0 ? (n ? 0.06 * heat * Math.min(1, 0.3 + part * 3) : 0.006 * heat) : 0.5) * off
          const [wa, wb] = [b.r ** 2 / (a.r ** 2 + b.r ** 2), a.r ** 2 / (a.r ** 2 + b.r ** 2)]
          const to: V3 = [(b.at[0] - a.at[0]) / d, (b.at[1] - a.at[1]) / d, (b.at[2] - a.at[2]) / d]
          a.at = add(a.at, to, k * wa)
          b.at = add(b.at, to, -k * wb)
        }
      for (const k of kids) k.at = [k.at[0] * (1 - 0.03 * heat), k.at[1] * (1 - 0.03 * heat), k.at[2] * (1 - 0.03 * heat)]
    }
    // Then some come forward and some step back.
    if (deep) for (const k of kids) k.at[2] = (chance(k.id, 9) - 0.5) * 1.2 * k.r
  }

  function around(kids: Knot[]): { at: V3; r: number } {
    if (!deep) {
      const c = packEnclose(kids.map((k) => ({ x: k.at[0], y: k.at[1], r: k.r })))
      return { at: [c.x, c.y, 0], r: c.r }
    }
    let at: V3 = [0, 0, 0]
    for (let i = 1; i < 60; i++) {
      const far = kids.reduce((m, k) => (dist(k.at, at) + k.r > dist(m.at, at) + m.r ? k : m))
      at = add(at, [far.at[0] - at[0], far.at[1] - at[1], far.at[2] - at[2]], 0.5 / i)
    }
    return { at, r: Math.max(...kids.map((k) => dist(k.at, at) + k.r)) }
  }

  /** A genre with what is in it. Its own songs form a ball without a rim (id below zero). */
  function build(g: number): Knot | null {
    const below = (kidsOf.get(g) ?? []).map(build).filter((k) => !!k)
    const mine = own.get(g) ?? 0
    if (!below.length) return mine ? { id: g, r: radius(mine) + 0.25, at: [0, 0, 0], kids: [] } : null
    if (mine) below.push({ id: -g, r: radius(mine), at: [0, 0, 0], kids: [] })
    below.sort((a, b) => b.r - a.r)
    settle(below, below.map((k) => k.id), g)
    const { at, r } = around(below)
    for (const k of below) k.at = add(k.at, at, -1)
    return { id: g, r: r * 1.05 + 0.35, at: [0, 0, 0], kids: below }
  }
  const top = roots.map(build).filter((k) => !!k)
  if (own.get(LOOSE)) top.push({ id: LOOSE, r: radius(own.get(LOOSE)!), at: [0, 0, 0], kids: [] })
  top.sort((a, b) => b.r - a.r)
  settle(top, top.map((k) => k.id), -1)
  const world = top.length ? around(top) : { at: [0, 0, 0] as V3, r: 1 }

  const balls = new Map<number, Ball>()
  const put = (k: Knot, from: V3, depth: number, parent: number) => {
    const at = add(from, k.at)
    balls.set(k.id, { id: k.id, name: k.id === LOOSE ? 'No genre' : (byId.get(Math.abs(k.id))?.name ?? ''), at, r: k.r, depth, songs: k.id > 0 ? Math.round(music(k.id)) : Math.round(own.get(-k.id) ?? 0), kids: k.kids.map((c) => c.id), parent })
    k.kids.forEach((c) => put(c, at, depth + 1, k.id))
  }
  const start: V3 = [-world.at[0], -world.at[1], -world.at[2]]
  top.forEach((k) => put(k, start, 0, -1))

  // Turn every group so that what is shared with another family looks towards it.
  const seat = (g: number) => balls.get(-g) ?? balls.get(g)
  const turn = (g: number) => {
    const b = balls.get(g)!
    let [sin, cos] = [0, 0]
    const all = inside.get(g) ?? new Set([g])
    for (const [k, n] of between) {
      const [x, y] = k.split('-').map(Number)
      if (all.has(x) === all.has(y)) continue
      const [i, o] = all.has(x) ? [seat(x), seat(y)] : [seat(y), seat(x)]
      if (!i || !o) continue
      const [ax, ay, bx, by] = [i.at[0] - b.at[0], i.at[1] - b.at[1], o.at[0] - b.at[0], o.at[1] - b.at[1]]
      sin += (n * (ax * by - ay * bx)) / (Math.hypot(bx, by) || 1)
      cos += (n * (ax * bx + ay * by)) / (Math.hypot(bx, by) || 1)
    }
    if (sin || cos) {
      const t = Math.atan2(sin, cos)
      const move = (id: number) => {
        const k = balls.get(id)!
        const [dx, dy] = [k.at[0] - b.at[0], k.at[1] - b.at[1]]
        k.at = [b.at[0] + dx * Math.cos(t) - dy * Math.sin(t), b.at[1] + dx * Math.sin(t) + dy * Math.cos(t), k.at[2]]
        k.kids.forEach(move)
      }
      b.kids.forEach(move)
    }
    b.kids.filter((c) => (balls.get(c)?.kids.length ?? 0) > 0).forEach(turn)
  }
  if (!was?.size) top.filter((k) => k.kids.length).forEach((k) => turn(k.id))

  const bridges: Bridge[] = []
  const near = new Map<string, Bridge>()
  for (const [k, n] of between) {
    const [a, b] = k.split('-').map(Number)
    const [A, B] = [seat(a), seat(b)]
    if (!A || !B) continue
    const gap = dist(A.at, B.at) - A.r - B.r
    const one = { a: A.id, b: B.id, songs: n, near: gap < Math.min(A.r, B.r) * 0.9 }
    bridges.push(one)
    near.set(k, one)
  }
  bridges.sort((a, b) => b.songs - a.songs)

  // The songs. Typical ones in the middle: ordered by how far their sound lies from the middle of their genre.
  const at = new Float32Array(songs.length * 3)
  const seats = new Map<number, number[]>()
  songs.forEach((s, i) => {
    const link = s.genres.length > 1 ? near.get(pair(s.genres[0], s.genres[1])) : undefined
    if (link?.near) {
      const [A, B] = [seat(s.genres[0])!, seat(s.genres[1])!]
      const d = dist(A.at, B.at)
      // Middle between the two rims, not between the two centres: a big genre doesn't swallow the bridge.
      const whole = s.shares[0] + s.shares[1]
      const mid = (A.r + (d - B.r)) / 2 / d
      const lean = (s.shares[0] / whole - 0.5) * 2
      const reach = Math.max(A.r + B.r - d, Math.min(A.r, B.r) * (deep ? 0.7 : 0.3)) / d
      const t = mid - lean * reach * 0.5 + (chance(s.id, 1) - 0.5) * reach * 0.45
      const u: V3 = [(B.at[0] - A.at[0]) / d, (B.at[1] - A.at[1]) / d, (B.at[2] - A.at[2]) / d]
      const side: V3 = Math.abs(u[2]) > 0.9 ? [1, 0, 0] : [-u[1] / Math.hypot(u[0], u[1]), u[0] / Math.hypot(u[0], u[1]), 0]
      const x = (A.r ** 2 - B.r ** 2 + d * d) / (2 * d)
      const wide = Math.max(Math.sqrt(Math.max(0, A.r ** 2 - x * x)), Math.min(A.r, B.r) * (deep ? 0.6 : 0.3)) * 0.82
      const w = (chance(s.id, 2) + chance(s.id, 3) - 1) * wide * (1 - Math.abs(lean) * 0.3)
      let p = add(add(A.at, u, t * d), side, w)
      if (deep) {
        const third: V3 = [u[1] * side[2] - u[2] * side[1], u[2] * side[0] - u[0] * side[2], u[0] * side[1] - u[1] * side[0]]
        p = add(p, third, (chance(s.id, 4) + chance(s.id, 5) - 1) * wide)
      }
      at.set(p, i * 3)
      return
    }
    const g = s.genres[0] ?? LOOSE
    const b = seat(g)?.id ?? LOOSE
    const l = seats.get(b)
    if (l) l.push(i)
    else seats.set(b, [i])
  })
  for (const [g, those] of seats) {
    const b = balls.get(g)
    if (!b) continue
    const heard = those.filter((i) => songs[i].sx !== null)
    const mean = (k: 'sx' | 'sy') => heard.reduce((n, i) => n + songs[i][k]!, 0) / Math.max(1, heard.length)
    const [mx, my] = [mean('sx'), mean('sy')]
    const far = (i: number) => (songs[i].sx === null ? 9 + chance(songs[i].id, 6) : Math.hypot(songs[i].sx! - mx, songs[i].sy! - my))
    const order = those.map((i) => [far(i), i] as const).sort((a, c) => a[0] - c[0])
    const n = order.length
    order.forEach(([, i], k) => {
      const turnBy = k * GOLDEN
      if (deep) {
        const r = b.r * 0.9 * Math.cbrt((k + 0.5) / n)
        // Two numbers that never fall into step fill the ball evenly.
        const y = 1 - 2 * ((k * 0.7548777) % 1)
        const s = Math.sqrt(1 - y * y)
        const t = ((k * 0.5698403) % 1) * 2 * Math.PI
        at.set(add(b.at, [Math.cos(t) * s, y, Math.sin(t) * s], r), i * 3)
      } else {
        // A little off its seat, so it looks grown and not laid out.
        const off: V3 = [(chance(songs[i].id, 7) - 0.5) * 0.8, (chance(songs[i].id, 8) - 0.5) * 0.8, 0]
        at.set(add(add(b.at, [Math.cos(turnBy), Math.sin(turnBy), 0], b.r * 0.9 * Math.sqrt((k + 0.4) / n)), off), i * 3)
      }
    })
  }
  return { balls, bridges, at, size: world.r }
}
