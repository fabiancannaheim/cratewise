<script lang="ts">
  // A playlist or a set as a flight over the library (D-105). "Fly through" plays ten seconds of
  // every song from its middle, and the light goes along.
  import { onDestroy } from 'svelte'
  import { ArrowLeft, Plane, Square } from '@lucide/svelte'
  import { api, ApiError, errorText, type MatchedFile, type PlaylistDetail } from '../lib/api'
  import { plural } from '../lib/format'
  import { fromList, play, player, pause, toggle, type Playing } from '../lib/player.svelte'
  import { route } from '../lib/router.svelte'
  import { draft } from '../lib/setdraft.svelte'
  import { dims, loadDims, usable } from '../lib/space/dims.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import FlightPath, { type Land, type Stop } from '../components/charts/FlightPath.svelte'

  type Song = { track: MatchedFile; hard: string[] }
  const MOST = 300
  const TASTE = 10 // seconds of every song
  const VIEWS = [
    { name: 'Tempo and energy', x: 'bpm', y: 'energy' },
    { name: 'Mood', x: 'valence', y: 'arousal' },
    { name: 'Groove', x: 'swing', y: 'pumping' },
    { name: 'Breaks and drops', x: 'without_bass', y: 'drop_jump' },
    { name: 'Sounds alike', x: 'sound_x', y: 'sound_y' },
  ]
  const id = $derived(Number(route.params.get('playlist')) || null)
  let name = $state('')
  let songs = $state.raw<Song[] | null>(null)
  let all = $state(0)
  let none = $state(false)
  let error = $state<string | null>(null)
  let again = $state(0)
  void loadDims()

  $effect(() => {
    const list = id
    void again
    let gone = false
    songs = null
    error = null
    none = false
    const load = async () => {
      let ids: number[]
      if (list) {
        const d = await api.get<PlaylistDetail>(`/api/playlists/${list}`)
        name = d.name
        ids = d.items.flatMap((it) => (it.match.track && it.match.status !== 'missing' ? [it.match.track.id] : []))
      } else {
        name = 'Your set'
        ids = draft.built?.songs.map((s) => s.track.id) ?? []
      }
      if (gone) return
      all = ids.length
      if (ids.length < 2) return void (none = true)
      const got = await api.post<{ songs: Song[] }>('/api/sets/describe', { track_ids: ids.slice(0, MOST), per_song: 5 })
      if (!gone) songs = got.songs
    }
    load().catch((e) => {
      if (gone) return
      if (e instanceof ApiError && e.status === 404) none = true
      else error = errorText(e)
    })
    return () => (gone = true)
  })

  // ---- the land, and where the songs are on it
  const known = $derived(new Set(usable().map((d) => d.key)))
  const views = $derived(VIEWS.filter((v) => (v.x.startsWith('sound_') ? known.has('arousal') : known.has(v.x) && known.has(v.y))))
  let chosen = $state(localStorage.getItem('cratewise.flight') ?? 'Sounds alike')
  const view = $derived(views.find((v) => v.name === chosen) ?? VIEWS[0])
  let shown = $state.raw<{ land: Land; at: Map<number, [number, number]> } | null>(null)
  $effect(() => {
    if (!songs || !dims.loaded) return
    const { x, y } = view
    const ids = [...new Set(songs.map((s) => s.track.id))]
    let gone = false
    Promise.all([api.get<Land>(`/api/tracks/land?x=${x}&y=${y}`), api.get<{ dots: { id: number; at: [number, number] }[] }>(`/api/tracks/map?ids=${ids.join()}&x=${x}&y=${y}`)]).then(
      ([land, map]) => {
        if (!gone) shown = near(land, new Map(map.dots.map((d) => [d.id, d.at])))
      },
      (e) => !gone && (error = errorText(e)),
    )
    return () => (gone = true)
  })
  /** Only the part of the land around the songs: a set often stays within a few BPM. */
  function near(land: Land, at: Map<number, [number, number]>): { land: Land; at: Map<number, [number, number]> } {
    if (land.x.key.startsWith('sound_') || !at.size) return { land, at }
    const cut = ([land.x, land.y] as const).map((a, k) => {
      const v = [...at.values()].map((p) => p[k])
      const [lo, hi] = [Math.min(...v), Math.max(...v)]
      const room = Math.max((hi - lo) * 0.25, (0.2 - (hi - lo)) / 2)
      return [Math.max(0, Math.floor((lo - room) * a.steps)), Math.min(a.steps, Math.ceil((hi + room) * a.steps))]
    })
    const [x, y] = ([land.x, land.y] as const).map((a, k) => ({ ...a, lo: a.lo + cut[k][0] * a.step, steps: cut[k][1] - cut[k][0], part: cut[k][1] - cut[k][0] < a.steps }))
    const into = (v: number, k: number, all: number) => (v * all - cut[k][0]) / (cut[k][1] - cut[k][0])
    return {
      land: { x, y, cells: land.cells.filter(([i, j]) => i >= cut[0][0] && i < cut[0][1] && j >= cut[1][0] && j < cut[1][1]).map(([i, j, n, g]) => [i - cut[0][0], j - cut[1][0], n, g]) },
      at: new Map([...at].map(([id, [u, v]]) => [id, [into(u, 0, land.x.steps), into(v, 1, land.y.steps)]])),
    }
  }
  const stops = $derived<Stop[]>((songs ?? []).map(({ track: t, hard }) => ({ id: t.id, title: t.title, artist: t.artist, hard, at: shown?.at.get(t.id) ?? null })))
  const lost = $derived(shown ? stops.filter((s) => !s.at).length : 0)
  const hard = $derived(stops.filter((s) => s.hard.length).length)

  // ---- listening
  const tracks = $derived((songs ?? []).map((s) => s.track as Playing))
  let last = $state<number | null>(null) // the same song may be in it twice
  const now = $derived.by(() => {
    const t = player.track?.id
    if (last !== null && stops[last]?.id === t) return last
    const i = stops.findIndex((s) => s.id === t)
    return i < 0 ? null : i
  })
  let flying = $state(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  function stopFlying() {
    flying = false
    clearTimeout(timer)
  }
  function hear(i: number) {
    stopFlying()
    if (now === i) return toggle()
    last = i
    play(tracks[i], { list: fromList(tracks) })
  }
  function taste(i: number) {
    if (i >= tracks.length) {
      stopFlying()
      return pause()
    }
    flying = true
    last = i
    play(tracks[i], { startAt: (tracks[i].duration_s ?? 0) * 0.45, list: fromList(tracks) })
    timer = setTimeout(() => {
      // Paused, or another song chosen: the flight is over.
      if (player.track?.id === tracks[i]?.id && player.playing) taste(i + 1)
      else stopFlying()
    }, TASTE * 1000)
  }
  function fly() {
    if (!flying) return taste(now !== null && now < tracks.length - 1 ? now : 0)
    stopFlying()
    pause()
  }
  onDestroy(stopFlying)
  // A file that is gone or can't be played: on to the next song.
  $effect(() => {
    if (!flying || !player.error) return
    const i = last! + 1
    clearTimeout(timer)
    timer = setTimeout(() => taste(i), 600)
    return () => clearTimeout(timer)
  })

  let strip = $state<HTMLOListElement>()
  $effect(() => {
    if (now !== null) strip?.children[now]?.scrollIntoView({ block: 'nearest', inline: 'center' })
  })
</script>

<div class="flight">
  {#if none}
    <EmptyState icon={Plane} title="Nothing to fly over yet" text="A flight needs at least two songs that are in your library.">
      <a class="button" href="#/playlists">Go to the playlists</a>
    </EmptyState>
  {:else if error}
    <Loading {error} onretry={() => again++} />
  {:else}
    <header>
      <button class="ghost icon" aria-label="Back" title="Back" onclick={() => history.back()}><ArrowLeft size={18} /></button>
      <div class="who">
        <h1 title={name}>{name || ' '}</h1>
        <p class="muted num">{#if songs}{plural(songs.length, 'song')}{#if all > songs.length}{' '}(the first of {all}){/if}, {hard ? plural(hard, 'hard transition') : 'no hard transitions'}{:else}&nbsp;{/if}</p>
      </div>
      <button class="primary big" disabled={!songs} title="{TASTE} seconds of every song" onclick={fly}>{#if flying}<Square size={16} fill="currentColor" /> Stop{:else}<Plane size={18} /> Fly through{/if}</button>
    </header>
    <div class="views" role="group" aria-label="Views">
      {#each views as v (v.name)}<button class="pill" aria-pressed={view === v} onclick={() => localStorage.setItem('cratewise.flight', (chosen = v.name))}>{v.name}</button>{/each}
    </div>
    {#if shown && songs}
      <FlightPath land={shown.land} {stops} {now} bpm={player.track?.bpm ?? null} playing={player.playing} onplay={hear} />
      <ol bind:this={strip} aria-label="The songs in their order">
        {#each stops as s, i (i)}
          <li class={{ on: i === now }}>
            <PlayCover trackId={s.id} seed={s.artist} size={56} on={i === now && player.playing} name={s.title} onclick={() => hear(i)} />
            <span class="clip"><b class="num">{i + 1}</b> {s.title}</span>
            <span class="clip why">{#if s.hard.length}{s.hard.includes('key') ? 'Keys clash' : 'Tempo jumps'}{/if}</span>
          </li>
        {/each}
      </ol>
      <p class="how">
        The land is your library{#if view.x !== 'sound_x'}{' '}around these songs{/if}: the higher, the more songs you own there. The line is this set, from song to song; short steps keep the mood, long ones change it{#if hard}, red ones are hard to mix{/if}.
        {#if lost}{plural(lost, 'song')} can’t be shown here, because a value is missing.{/if}
      </p>
    {:else}
      <div class="wait" role="status"><Plane size={32} /><p>Getting ready…</p></div>
    {/if}
  {/if}
</div>

<style>
  .flight {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    height: 100%;
    min-height: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-6) var(--s-7) 0;
  }
  .who {
    flex: 1;
    min-width: 0;
  }
  h1,
  header p {
    margin: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  h1 {
    font-size: var(--t-5);
  }
  .views {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    padding: 0 var(--s-7);
  }
  .pill {
    border-radius: var(--r-full);
    background: none;
    box-shadow: inset 0 0 0 1px var(--border-strong);
    color: var(--muted);
  }
  .pill[aria-pressed='true'] {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 1px var(--accent);
    color: var(--text);
  }
  ol {
    flex: none;
    display: flex;
    gap: var(--s-4);
    margin: 0;
    padding: var(--s-3) var(--s-7);
    overflow-x: auto;
    list-style: none;
  }
  li {
    flex: none;
    width: 108px;
    font-size: var(--t-2);
    color: var(--muted);
  }
  li.on {
    color: var(--text);
  }
  li .clip {
    display: block;
    margin-top: var(--s-1);
  }
  .why {
    min-height: 1.4em;
    color: var(--bad);
  }
  .wait {
    flex: 1;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: var(--s-4);
    color: var(--muted);
  }
  .wait p,
  .how {
    margin: 0;
  }
  .how {
    padding: 0 var(--s-7) var(--s-5);
    font-size: var(--t-2);
    color: var(--muted);
  }
</style>
