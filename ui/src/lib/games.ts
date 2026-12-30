// The genre games (D-120): what the server says about a game, and what a round needs.
import type { Playing } from './player.svelte'

export type Song = Playing & { title: string; start_s: number }
export type Kind = 'odd' | 'home' | 'check' | 'split' | 'vibe' | 'wander'
export type Place = { kind: Kind; genre_id: number | null; name: string; songs: number; covers: number[] }
export type Home = { id: number; name: string; song: Song }
export type Round = { place: number; songs: Song[]; homes: Home[]; /** check: the two genres to tell apart */ pair?: { id: number; name: string }[]; /** split: the pairs to choose from, then the two chosen */ pairs?: [Song, Song][]; ends?: [Song, Song]; /** wander: the genre the song is in */ in?: { id: number; name: string } }
export type Game = {
  id: number
  kind: Kind
  genre_id: number | null
  name: string
  total: number
  done: number
  settled: boolean
  /** about one song that is in the wrong place */
  single: boolean
  round: Round | null
  /** vibe: the song it started from */
  seed: Song | null
}
/** A genre a decision touched: how many songs it had and has, and which ones went and came. */
export type Moved = { id: number; name: string; was: number; now: number; gone: Song[]; came: Song[] }
export type Do = 'out' | 'borderline' | 'stay' | 'live'
/** "Can you tell them apart?": what an answer would come to. */
export type CheckItem = { song: Song; from: number; said: number[]; do: 'stay' | 'live' | 'out' | 'unsure' }
export type CheckReport = {
  verdict: 'clear' | 'partly' | 'same' | 'few'
  right: number
  answers: number
  sides: { id: number; name: string; heard: number; right: number }[]
  items: CheckItem[]
}
/** "Two things in here?": what was sorted, and what more would go there. */
export type SplitReport = {
  verdict: 'same' | 'few' | 'heard' | 'unheard'
  right: number
  answers: number
  sides: { songs: Song[]; more: Song[] }[]
  both: Song[]
}
/** "Collect the vibe": the songs taken, others like them, and the genres they are in now. */
export type VibeReport = { songs: Song[]; more: Song[]; taken: number; offered: number; live: { id: number; name: string; songs: number }[] }
/** "Wander": what fits where it is, what doesn't, and the genres where more than one song was off. */
export type Doubt = { song: Song; genre: { id: number; name: string }; close: { id: number; name: string }[]; /** sorted out since: the genres it is in now */ moved: string[] | null }
export type WanderReport = { fits: Doubt[]; off: Doubt[]; often: { id: number; name: string; songs: number }[]; answers: number }
export type Item = { song: Song; do: Do; genres: { id: number; name: string }[]; heard: boolean; like?: number; share?: number | null }

/** What a round is given. `picked`: songs (odd) or genres (home); `share`: how much of the song is the first of two genres. */
export type RoundProps = {
  game: Game
  round: Round
  picked: number[]
  borderline: boolean
  share: number
  onpick: (ids: number[], borderline: boolean, share?: number) => void
  hear: (s: Song) => void
}
/** A place between two genres in words. Nobody hears the difference between 63 and 67 percent. */
export function between(a: string, b: string, share: number): string {
  if (share < 0.5) return between(b, a, 1 - share)
  if (share === 0.5) return `${a} and ${b}, equally`
  if (share < 0.65) return `A little more ${a} than ${b}`
  return share < 0.82 ? `Mostly ${a}, some ${b}` : `${a}, with a touch of ${b}`
}
/** The longest name a genre can have (core/genres.py). */
export const LONGEST_NAME = 80
/** A name for what has none yet. */
export const likeName = (title: string) => {
  const s = `Like ${title}`
  return s.length > LONGEST_NAME ? `${s.slice(0, LONGEST_NAME - 1).trimEnd()}…` : s
}
export const titleOf = (s: Song) => `${s.title}${s.mix ? ` (${s.mix})` : ''}`
