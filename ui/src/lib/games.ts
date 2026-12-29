// The genre games (D-120): what the server says about a game, and what a round needs.
import type { Playing } from './player.svelte'

export type Song = Playing & { title: string; start_s: number }
export type Place = { kind: 'odd' | 'home'; genre_id: number | null; name: string; songs: number }
export type Home = { id: number; name: string; song: Song }
export type Round = { place: number; songs: Song[]; homes: Home[] }
export type Game = {
  id: number
  kind: 'odd' | 'home'
  genre_id: number | null
  name: string
  total: number
  done: number
  settled: boolean
  round: Round | null
}
export type Do = 'out' | 'borderline' | 'stay' | 'live'
export type Item = { song: Song; do: Do; genres: { id: number; name: string }[]; heard: boolean; like?: number }

/** What both looks of a round are given. `picked`: songs (odd) or genres (home). */
export type RoundProps = {
  game: Game
  round: Round
  picked: number[]
  borderline: boolean
  onpick: (ids: number[], borderline: boolean) => void
  hear: (s: Song) => void
}
export const titleOf = (s: Song) => `${s.title}${s.mix ? ` (${s.mix})` : ''}`
