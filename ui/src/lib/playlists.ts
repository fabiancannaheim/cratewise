// Own playlists (M22): make one, put tracks in, tell the user.
import { api, errorText, type PlaylistDetail } from './api'
import { ask } from './ask.svelte'
import { count } from './format'
import { fromList, play } from './player.svelte'
import { navigate } from './router.svelte'
import { toast } from './toast.svelte'

export const tracks = (n: number) => `${count(n)} song${n === 1 ? '' : 's'}`

/** Play a playlist from its first owned song. */
export async function playPlaylist(id: number): Promise<void> {
  try {
    const d = await api.get<PlaylistDetail>(`/api/playlists/${id}`)
    const files = d.items.flatMap((it) => (it.match.track && it.match.status !== 'missing' ? [it.match.track] : []))
    if (files.length) play(files[0], { list: fromList(files) })
    else toast('None of these songs is in your library yet.')
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
  }
}

const show = (id: number) => ({ label: 'Open', run: () => navigate('playlists', { id: String(id) }) })

/** A new playlist with these tracks, or with the owned songs of another playlist. */
export async function createPlaylist(
  name: string,
  from: { track_ids?: number[]; from_playlist?: number } = {},
  open = false,
): Promise<boolean> {
  try {
    const p = await api.post<PlaylistDetail>('/api/playlists', { name, ...from })
    if (open) navigate('playlists', { id: String(p.id) })
    toast(`“${p.name}” made${p.track_count ? ` with ${tracks(p.track_count)}` : ''}.`, open ? {} : { action: show(p.id) })
    return true
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return false
  }
}

export async function askNewPlaylist(): Promise<void> {
  const name = await ask({
    title: 'New playlist',
    action: 'Create',
    input: { label: 'Name', placeholder: 'Friday warm-up' },
  })
  if (name) await createPlaylist(name, {}, true)
}

export async function addToPlaylist(p: { id: number; name: string }, ids: number[]): Promise<boolean> {
  try {
    const r = await api.post<{ added: number; already: number }>(`/api/playlists/${p.id}/tracks`, { track_ids: ids })
    const before = r.already ? ` ${r.already === 1 ? '1 was' : `${count(r.already)} were`} already in it.` : ''
    toast(r.added ? `${tracks(r.added)} added to “${p.name}”.${before}` : `Nothing added to “${p.name}”.${before}`, { action: show(p.id) })
    return true
  } catch (e) {
    toast(errorText(e), { tone: 'error' })
    return false
  }
}
