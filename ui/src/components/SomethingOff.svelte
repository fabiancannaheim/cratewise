<script lang="ts">
  // "Something's off" (D-138): from the feeling that a song or a genre isn't right to the game that finds out.
  import { AudioLines, CircleHelp, Footprints, House, Pencil, Shuffle, Sparkles, Split } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import type { Game, Kind, Place } from '../lib/games'
  import { play } from '../lib/player.svelte'
  import { navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import Menu, { below, type MenuItem } from './Menu.svelte'

  let { genres = [], song = null, big = false, ask = '', main = false, onedit }: {
    /** The song's genres (none: it has none; left out: looked up), or the one genre this is about. */
    genres?: { id: number; name: string }[]
    song?: number | null
    big?: boolean
    /** That something is off was said already: the button says what comes next, and about what. */
    ask?: string
    /** The page's main action. */
    main?: boolean
    onedit?: () => void
  } = $props()

  let busy = $state(false)
  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)

  async function start(kind: Kind, genre: number | null) {
    if (busy) return
    busy = true
    try {
      const g = await api.post<Game>('/api/games', { kind, genre_id: genre, ...(song === null ? {} : { song_id: song }) })
      navigate('games', { id: String(g.id) })
      const first = g.round?.songs[0]
      if (first) play(first, { startAt: first.start_s, list: () => undefined })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }

  const WAYS: Partial<Record<Kind, Omit<Extract<MenuItem, object>, 'onclick'>>> = {
    odd: { label: 'Some songs don’t belong here', icon: Shuffle },
    check: { label: 'It sounds the same as another genre', icon: AudioLines },
    split: { label: 'There are two things in here', icon: Split },
    home: { label: 'Its songs belong somewhere finer', icon: House },
  }

  async function open(e: MouseEvent) {
    const at = below(e)
    if (song !== null) {
      let its = genres
      if (!its.length) {
        try {
          its = (await api.get<{ genres: { id: number; name: string }[] }>(`/api/tracks/${song}/genres`)).genres
        } catch (err) {
          return toast(errorText(err), { tone: 'error' })
        }
      }
      const not = its.map((g) => ({ label: `It isn’t ${g.name}`, icon: House, onclick: () => start('home', g.id) }))
      menu = { ...at, items: [...(not.length ? not : [{ label: 'It has no genre yet', icon: House, onclick: () => start('home', null) }]), { label: 'There is no word for this feeling', icon: Sparkles, onclick: () => start('vibe', null) }] }
      return
    }
    if (busy) return
    busy = true
    let can: Kind[] = []
    try {
      // Only the games that can start with this genre.
      const { places } = await api.get<{ places: Place[] }>('/api/games')
      can = places.filter((p) => p.genre_id === genres[0].id).map((p) => p.kind)
    } catch (err) {
      return toast(errorText(err), { tone: 'error' })
    } finally {
      busy = false
    }
    const items: MenuItem[] = (['odd', 'split', 'check', 'home'] as Kind[]).filter((k) => can.includes(k)).map((k) => ({ ...WAYS[k]!, onclick: () => start(k, genres[0].id) }))
    if (items.length) items.push({ label: 'I can’t say what it is', icon: Footprints, onclick: () => start('wander', genres[0].id) })
    if (onedit) items.push({ label: 'Its name or its place is wrong', icon: Pencil, onclick: onedit })
    if (items.length) menu = { ...at, items }
    else toast('There are too few analyzed songs here to find out by ear.')
  }
</script>

<button class={main ? 'primary' : ask ? 'ghost' : big ? 'ghost big' : 'small ghost'} aria-label={ask ? `${song === null ? 'Check the genre' : 'Find its place'}: ${ask}` : undefined} disabled={busy} onclick={open}
  title={song === null ? 'Find out by ear what isn’t right' : 'Hear this song beside genres it sounds close to, and decide'}><CircleHelp size={big || ask ? 16 : 12} /> {ask ? (song === null ? 'Check the genre' : 'Find its place') : 'Something’s off'}</button>
{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
