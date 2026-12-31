/** What the club check knows about the songs of one playlist, asked without a click. */
import { api, type ClubFound } from './api'
import { whenJobFinishes } from './jobs.svelte'
import { fromList, play, player, seek } from './player.svelte'

export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** Start a little before, so the fault is heard coming. */
export function listenAt(t: ClubFound, at: number): void {
  const from = Math.max(0, at - 3)
  if (player.track?.id === t.id) {
    seek(from)
    if (!player.playing) play(t)
  } else play(t, { startAt: from, list: fromList([t]) })
}

/** `playlist`: which one; called again when what it reads changes. */
export function clubMarks(playlist: () => number | null) {
  let found = $state.raw(new Map<number, ClubFound>())
  let runs = $state(0)
  let turn = 0
  let of: number | null = null
  $effect(() => whenJobFinishes(() => runs++))
  $effect(() => {
    const id = playlist()
    void runs
    const mine = ++turn
    if (id !== of) found = new Map()
    of = id
    if (id === null) return
    api.post<{ found: ClubFound[] }>('/api/playlists/check', { playlists: [id] }).then(
      (r) => mine === turn && (found = new Map(r.found.map((t) => [t.instead_of ?? t.id, t]))),
      () => {}, // the songs are still there to play; "Check for the club" says what went wrong
    )
  })
  return {
    get found() {
      return found
    },
  }
}
