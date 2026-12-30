// Friends' libraries (M35). Their songs are facts to look at: they have no file and no place in
// the own library, so nothing here goes near the player, the editor or the playlists.
import { api, errorText, type Job } from './api'
import { count } from './format'
import { whenJobDone } from './jobs.svelte'
import type { Playing } from './player.svelte'
import { toast } from './toast.svelte'

export type Friend = {
  id: number
  name: string
  their_name: string
  updated_at: string
  loaded_at: string
  songs: number
  playlists: number
  counts: Overlap | null
}
/** How our libraries overlap, in songs; `mine`: only I have them. */
export type Overlap = { owned: number; owned_edit: number; uncertain: number; missing: number; mine: number }
export type Compared = { counts: Overlap | null; fresh: boolean; job: number | null }
export type FriendAbout = {
  playlists: { id: number; name: string; songs: number }[]
  genres: { name: string; songs: number }[]
}
/** A song as a list of facts: from a friend's library, or as it would be in my file. */
export type Facts = {
  artist: string
  title: string
  mix?: string | null
  album?: string | null
  label?: string | null
  year?: number | null
  genres?: string | string[] | null
  bpm?: number | null
  key?: string | null
  energy?: number | null
  duration?: number | null
  format?: string | null
  isrc?: string | null
  /** In my library: this song, another edit of it, maybe, or not. `note` says what I have. */
  have?: 'owned' | 'owned_edit' | 'uncertain' | 'missing' | null
  note?: string | null
  /** Why it suits my library: how many of my songs share this. */
  why?: { kind: 'artist' | 'label' | 'genre'; name: string; songs: number }[]
  /** With `uncertain`: the file of mine that may be this song. */
  my?: Playing & { bpm: number | null; key: string | null } | null
  /** What I answered to "is it the same song?", if that decided it. */
  said?: { track_id: number; verdict: 'same' | 'not' } | null
  /** Its number on the shopping list. */
  wanted?: number | null
  id?: number
}
export type Wish = {
  id: number
  artist: string
  title: string
  mix: string | null
  bpm: number | null
  key: string | null
  duration: number | null
  from_name: string | null
  have: 'owned' | 'owned_edit' | 'uncertain' | 'missing'
  note: string | null
  text: string
  query: string
  beatport: string
  bandcamp: string
}

/** My name, and the shared folder if I use one. */
export type ShareState = {
  name: string
  folder: string | null
  file: string | null
  written_at: string | null
  error: string | null
  genres: boolean
  playlists: number[]
  found: { file: string; name: string; songs: number; updated: string }[]
  problems: { file: string; friend: number | null; why: string; since: string }[]
  /** Friends whose file is no longer in the folder. */
  gone: number[]
  remove_later: number
}

export const FILE_END = '.cratewise-share'

type Read = { friend: number | null; state: 'new' | 'updated' | 'same' | 'older' | 'refused'; songs?: number; why?: string }

/** Read a friend's file. The answer: which friend, or null with a message shown. */
export async function openFriendFile(file: File): Promise<number | null> {
  let id: number
  try {
    id = (await api.send<{ job_id: number }>('/api/friends/open', file)).job_id
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return null
  }
  const job = await new Promise<Job>((done) => whenJobDone(id, done))
  const got = job.result as unknown as Read | null
  if (!got || got.state === 'refused') {
    toast(got?.why ?? job.message ?? 'The file could not be read.', { tone: 'error' })
    return null
  }
  if (got.state === 'same') toast('You already have this version.', { tone: 'info' })
  else if (got.state === 'older') toast('This file is older than the one you have. Nothing was changed.', { tone: 'info' })
  else toast(`${got.state === 'new' ? 'Added' : 'Updated'}: ${count(got.songs ?? 0)} songs`)
  return got.friend
}
