<script lang="ts">
  // The genre games (D-120): pick a place, a few rounds by ear, a proposal, a decision, and what it changed.
  // Titles are shown, what Cratewise believes is not.
  import { ArrowLeft, CircleHelp, Undo2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { loadGenres, undoGenreStep } from '../lib/genres.svelte'
  import { play, player, toggle } from '../lib/player.svelte'
  import { href, navigate, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'
  import { invite, type Game, type Moved, type Place, type Song } from '../lib/games'
  import Artwork from '../components/Artwork.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Check from '../components/games/Check.svelte'
  import CheckResult from '../components/games/CheckResult.svelte'
  import Pairs from '../components/games/Pairs.svelte'
  import SplitResult from '../components/games/SplitResult.svelte'
  import SongPicker from '../components/SongPicker.svelte'
  import Vibe from '../components/games/Vibe.svelte'
  import VibeResult from '../components/games/VibeResult.svelte'
  import Wander from '../components/games/Wander.svelte'
  import WanderResult from '../components/games/WanderResult.svelte'
  import Field from '../components/games/Field.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import Proposal from '../components/games/Proposal.svelte'

  let places = $state.raw<Place[] | null>(null)
  let game = $state.raw<Game | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)
  let picked = $state<number[]>([])
  let borderline = $state(false)
  let share = $state(0.5) // of the first of two genres
  let early = $state(false)
  let which = $state(0) // split: the pair on show
  let after = $state.raw<Place | null>(null) // what helps most after this game
  let done = $state.raw<{ step: number; moved: Moved[] } | null>(null)

  const id = $derived(route.params.get('id'))

  async function load() {
    error = null
    try {
      await loadGenres()
      if (id) game = await api.get<Game>(`/api/games/${id}`)
      else {
        game = null
        places = (await api.get<{ places: Place[] }>('/api/games')).places
      }
    } catch (e) {
      error = errorText(e)
    }
  }
  $effect(() => {
    void id
    if (id !== String(game?.id ?? '')) {
      done = null
      early = route.params.get('end') === '1' // back from a game that a wander led to
      void load()
    }
  })
  onMount(() => () => (ui.deck = null))
  const over = $derived(!!game && !game.single && (!!done || game.settled))
  $effect(() => {
    void done // after "Undo it all" it can be another one
    after = null
    if (!over) return
    let gone = false
    api.get<{ next: Place | null }>('/api/games/next').then((r) => { if (!gone) after = r.next }, () => undefined)
    return () => (gone = true)
  })

  const FIRST = 6 // the biggest genres; the others on request
  let all_ = $state<Record<string, boolean>>({})
  const round = $derived(early ? null : (game?.round ?? null))
  const all = $derived(round ? [...round.songs, ...(round.pairs ?? []).flat(), ...(round.ends ?? []), ...(game?.seed ? [game.seed] : []), ...round.homes.map((h) => h.song)] : [])
  // The waveforms on this page are the player: no second one below.
  $effect(() => {
    ui.deck = all.some((s) => s.id === player.track?.id) ? (player.track?.id ?? null) : null
  })
  const hear = (s: Song) => (player.track?.id === s.id ? toggle() : play(s, { startAt: s.start_s, list: () => undefined }))

  let choosing = $state(false) // vibe: the song to start from
  async function start(p: { kind: Place['kind']; genre_id: number | null; song_id?: number }) {
    if (busy) return
    busy = true
    try {
      const g = await api.post<Game>('/api/games', p.song_id ? { kind: p.kind, song_id: p.song_id } : { kind: p.kind, genre_id: p.genre_id })
      game = g
      done = null
      early = false
      picked = []
      navigate('games', { id: String(g.id) })
      if (g.round) play(g.round.songs[0], { startAt: g.round.songs[0].start_s, list: () => undefined })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  async function go(request: () => Promise<Game>) {
    if (busy) return
    busy = true
    try {
      const sounded = player.playing || player.loading
      game = await request()
      early = false
      picked = []
      borderline = false
      const first = game.round?.songs[0]
      if (first && sounded) play(first, { startAt: first.start_s, list: () => undefined })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  const say = (body: object) => game && round && go(() => api.put<Game>(`/api/games/${game!.id}/rounds/${round.place}`, body))
  const odd = $derived(game?.kind === 'odd')
  const check = $derived(game?.kind === 'check')
  const vibe = $derived(game?.kind === 'vibe')
  const wander = $derived(game?.kind === 'wander')
  const split = $derived(game?.kind === 'split')
  let gone = $state<number | null>(null) // the genre or the side the song is flying to
  async function put(side: number) {
    if (busy || gone !== null) return
    gone = side
    await new Promise((r) => setTimeout(r, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 200))
    await say({ what: 'side', side })
    gone = null
  }
  function another() {
    if (!round?.pairs) return
    which = (which + 1) % round.pairs.length
    if (player.playing || player.loading) hear(round.pairs[which][0])
  }
  async function tell(genres: number[]) {
    if (busy || gone !== null) return
    if (genres.length === 1) {
      gone = genres[0]
      await new Promise((r) => setTimeout(r, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 200))
    }
    await say({ what: 'home', genres })
    gone = null
  }
  function enough() {
    early = true
    if (wander) navigate('games', { id: String(game!.id), end: '1' })
  }
  const next = () =>
    picked.length && say(odd ? { what: 'odd', song: picked[0] } : { what: 'home', genres: picked, fit: borderline ? 'borderline' : null, share: picked.length === 2 ? share : null })
  const undo = () => game?.done && !game.settled && go(() => api.del<Game>(`/api/games/${game!.id}/rounds/last`))
  function pick(ids: number[], edge: boolean, part = 0.5) {
    picked = ids
    borderline = edge && ids.length === 1
    share = part
  }

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || typing(e) || e.altKey || !round) return
    const k = e.key.toLowerCase()
    const on = e.target as HTMLElement
    if ((e.ctrlKey || e.metaKey) && k !== 'z') return
    if ((k === ' ' || k === 'enter') && on.closest('button, a, [role="slider"]')) return
    if (k.startsWith('arrow') && on.closest('[role="slider"]')) return
    if (check && round.pair && ['arrowleft', 'arrowright', 'b'].includes(k)) {
      void tell(k === 'b' ? round.pair.map((g) => g.id) : [round.pair[k === 'arrowleft' ? 0 : 1].id])
      e.preventDefault()
      e.stopPropagation()
      return
    }
    if (vibe) {
      const n = /^Digit([1-6])$/.exec(e.code)
      const s = n && round.songs[Number(n[1]) - 1]
      if (s && e.shiftKey) picked = picked.includes(s.id) ? picked.filter((x) => x !== s.id) : [...picked, s.id]
      else if (s) hear(s)
      else if (k === '0' && game?.seed) hear(game.seed)
      else if (k === 'enter') void say({ what: 'some', songs: picked })
      else if (k === 'z') void undo()
      else if (k === ' ') hear(all.find((x) => x.id === player.track?.id) ?? round.songs[0])
      else return
      e.preventDefault()
      e.stopPropagation()
      return
    }
    if (wander) {
      const what = ({ enter: 'fits', arrowup: 'fits', o: 'off', arrowdown: 'unsure' } as Record<string, string>)[k]
      if (what) void say({ what })
      else if (k === 'z') void undo()
      else if (k === ' ' || k === '1') hear(round.songs[0])
      else return
      e.preventDefault()
      e.stopPropagation()
      return
    }
    if (split) {
      const turn = k === 'arrowleft' ? 0 : k === 'arrowright' ? 1 : null
      if (turn !== null) round.pairs ? hear(round.pairs[which][turn]) : void put(turn)
      else if (round.pairs && k === 'enter') void say({ what: 'pair', pair: which })
      else if (round.pairs && k === 'n') another()
      else if (!round.pairs && k === 'b') void say({ what: 'both' })
      else if (!round.pairs && k === 'arrowdown') void say({ what: 'unsure' })
      else if (!round.pairs && (k === '1' || k === '2')) hear(round.ends![Number(k) - 1])
      else if (k === 'arrowup') void say({ what: 'none' })
      else if (k === 'z') void undo()
      else if (k === ' ') hear(all.find((s) => s.id === player.track?.id) ?? round.songs[0])
      else return
      e.preventDefault()
      e.stopPropagation()
      return
    }
    const digit = /^Digit([1-4])$/.exec(e.code)
    if (digit && !check) {
      const n = Number(digit[1]) - 1
      const target = odd ? round.songs[n] : round.homes[n]
      if (!target) return
      if (!e.shiftKey) hear('song' in target ? target.song : target)
      else if (picked.includes(target.id)) pick(picked.filter((p) => p !== target.id), borderline)
      else pick(odd ? [target.id] : [...picked, target.id].slice(-2), borderline)
    } else if (k === 'z') void undo()
    else if (k === 'enter' && !check) void next()
    else if (k === 'b' && !odd && !check && picked.length === 1) borderline = !borderline
    else if (k === 'arrowup') void say({ what: odd ? 'all' : 'none' })
    else if (k === 'arrowdown') void say({ what: 'unsure' })
    else if (k === ' ') hear(all.find((s) => s.id === player.track?.id) ?? round.songs[0])
    else if (k === '0' && !odd && !check) hear(round.songs[0])
    else return
    e.preventDefault()
    e.stopPropagation() // the player bar listens for the same keys
  }
  const panels = $derived(
    [
      { kind: 'home', title: 'Where does it live?', text: 'A song without a real genre, and a few genres it sounds close to. You decide where it belongs.' },
      { kind: 'odd', title: 'Odd one out', text: 'Three songs of one genre. Which one doesn’t belong, or do they all?' },
      { kind: 'check', title: 'Can you tell them apart?', text: 'Ten songs without their names, from a genre and the one closest to it. Do you hear the border?' },
      { kind: 'split', title: 'Two things in here?', text: 'A genre that holds more than one feeling. Choose two songs that differ, and sort ten more between them.' },
    ].map((p) => ({ ...p, places: (places ?? []).filter((x) => x.kind === p.kind) })).filter((p) => p.places.length),
  )
</script>

{#snippet on(p: Place)}
  <section class="on" aria-label="What helps most now">
    <div>
      <h2>{invite(p).title}</h2>
      <p class="muted">{invite(p).why}</p>
    </div>
    <button disabled={busy} onclick={() => start(p)}>{invite(p).action}</button>
  </section>
{/snippet}

<svelte:window onkeydowncapture={keydown} />

<div class="games">
  <header>
    <button class="ghost icon" aria-label="Back" title="Back" onclick={() => (id && !game?.single ? navigate('games') : window.history.back())}><ArrowLeft size={18} /></button>
    <span class="name">{game ? (game.single ? (game.genre_id === null ? 'One song' : `One song, now ${game.name}`) : odd ? `Odd one out: ${game.name}` : check ? `Can you tell them apart: ${game.name}` : split ? `Two things in ${game.name}?` : wander ? `Wander: ${game.name}` : game.name) : 'Genre games'}</span>
    {#if game && round && !game.single}
      <div class="bar" role="progressbar" aria-label="Rounds" aria-valuemin={0} aria-valuemax={game.total} aria-valuenow={game.done}>{#each { length: game.total } as _, i (i)}<i class={{ over: i < game.done, now: i === game.done }}></i>{/each}</div>
      <span class="num muted">{game.done + 1} of {game.total}</span>
      {#if game.done}<button onclick={enough}>That’s enough</button>{/if}
    {/if}
  </header>

  {#if error}
    <Loading {error} onretry={load} />
  {:else if !id}
    {#if !places}
      <Loading />
    {:else if !places.length}
      <EmptyState title="Not enough songs yet" text="The games need a few analyzed songs that have a genre.">
        <a class="button" href="#/jobs">Go to Activity</a>
      </EmptyState>
    {:else}
      <h1>Shape your genres</h1>
      <div class="ways">
      <section class="bags">
        <div>
          <h2>Pack your music into bags</h2>
          <p class="muted">Your top-level genres, all at once: which few record bags would you pack? About ten minutes.</p>
        </div>
        <a class="button" aria-label="Start: Pack your music into bags" href={href('bags')}>Start</a>
      </section>
      <section class="bags">
        <div>
          <h2>Collect the vibe</h2>
          <p class="muted">A feeling you have no word for. Start from one song that has it, and collect others. About five minutes.</p>
        </div>
        <button disabled={busy} onclick={() => (choosing = true)}>Choose a song</button>
      </section>
      <section class="bags">
        <div>
          <h2>Wander</h2>
          <p class="muted">Something is off, but you don’t know what. Ten songs Cratewise has doubts about: do they fit where they are? About four minutes.</p>
        </div>
        <button disabled={busy} aria-label="Start: Wander" onclick={() => start({ kind: 'wander', genre_id: null })}>Start</button>
      </section>
      </div>
      <div class="panels">
        {#each panels as p (p.kind)}
          <section>
            <div class="covers" aria-hidden="true">{#if p.places[0].covers.length === 4}{#each p.places[0].covers as c (c)}<Artwork trackId={c} size="fill" radius="0" />{/each}{/if}</div>
            <h2>{p.title}</h2>
            <p class="muted">{p.text} About four minutes.</p>
            <div class="places">
              {#each all_[p.kind] ? p.places : p.places.slice(0, FIRST) as x (x.genre_id)}<button class="place" disabled={busy} onclick={() => start(x)}><b>{x.name}</b> <span class="muted num">{x.songs.toLocaleString()} songs</span></button>{/each}
              {#if p.places.length > FIRST}<button class="ghost" aria-expanded={!!all_[p.kind]} onclick={() => (all_[p.kind] = !all_[p.kind])}>{all_[p.kind] ? 'Fewer genres' : `${p.places.length - FIRST} more genres`}</button>{/if}
            </div>
          </section>
        {/each}
      </div>
    {/if}
  {:else if !game}
    <Loading />
  {:else if done || game.settled}
    <section class="done">
      <h1>{done?.step ? 'Changed' : 'Done'}</h1>
      {#if done?.step}
        <ul>
          {#each done.moved as m (m.id)}
            <li>
              <h2><a href={href('genres', { g: String(m.id) })}>{m.name}</a> <span class="num muted">{m.now === m.was ? `${m.now} songs` : `${m.was} → ${m.now} songs`}</span></h2>
              {#each [[m.gone, 'No longer here'], [m.came, m.now > m.was ? 'New here' : 'Said to belong here']] as [Song[], string][] as [songs, what] (what)}
                {#if songs.length}
                  <div class="row"><span class="muted">{what}</span>{#each songs as s (s.id)}<PlayCover trackId={s.id} seed={s.artist} size={64} name={s.title} on={player.track?.id === s.id && player.playing} onclick={() => hear(s)} />{/each}</div>
                {/if}
              {/each}
            </li>
          {/each}
        </ul>
      {:else}<p class="muted">Your answers are kept.</p>{/if}
      <div class="acts">
        {#if game.single}<button class="primary big" onclick={() => window.history.back()}>Back to where you were</button>
        {:else}<button class="primary big" onclick={() => navigate('games')}>Another game</button>{/if}
        <a class="button big" href={href('genres')}>See the map</a>
        {#if done?.step}<button class="big ghost" onclick={async () => { await undoGenreStep(done!.step); done = { step: 0, moved: [] } }}><Undo2 size={18} /> Undo it all</button>{/if}
      </div>
      {#if after}
        {@render on(after)}
      {/if}
    </section>
  {:else if vibe && round && game.seed}
    <h1 class="ask">Which of these have the same feeling?</h1>
    <Vibe seed={game.seed} {round} {picked} {hear} onpick={(ids) => (picked = ids)} />
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big ghost" disabled={busy || !game.done} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
      <button class="primary big" disabled={busy} onclick={() => say({ what: 'some', songs: picked })}>{picked.length ? `Take ${picked.length}, next six` : 'None of these'} <kbd>↵</kbd></button>
    </div>
  {:else if wander && round?.in}
    <h1 class="ask">Does it fit in {round.in.name}?</h1>
    {#key round.place}<Wander {round} {hear} />{/key}
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big ghost" disabled={busy || !game.done} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'unsure' })}><CircleHelp size={18} /> Can’t tell <kbd>↓</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'off' })}>Something’s off <kbd>O</kbd></button>
      <button class="primary big" disabled={busy} onclick={() => say({ what: 'fits' })}>It fits <kbd>↵</kbd></button>
    </div>
  {:else if round?.pairs}
    <h1 class="ask">Do these two differ in the way you mean?</h1>
    <Pairs {round} {which} {hear} />
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big" disabled={busy} onclick={another}>Another pair <span class="num muted">{which + 1} of {round.pairs.length}</span> <kbd>N</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'none' })}>No pair does <kbd>↑</kbd></button>
      <button class="primary big" disabled={busy} onclick={() => say({ what: 'pair', pair: which })}>Yes, sort by this <kbd>↵</kbd></button>
    </div>
  {:else if round?.ends}
    <h1 class="ask">Which one is it more like?</h1>
    {#key round.place}<Check {round} {gone} {busy} {hear} onchoose={put} />{/key}
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big" disabled={busy} onclick={() => say({ what: 'both' })}>Both <kbd>B</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'none' })}>Neither <kbd>↑</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'unsure' })}><CircleHelp size={18} /> Can’t tell <kbd>↓</kbd></button>
      <button class="big ghost" disabled={busy || !game.done} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
    </div>
  {:else if round?.pair}
    <h1 class="ask">{round.pair[0].name} or {round.pair[1].name}?</h1>
    {#key round.place}<Check {round} {gone} {busy} {hear} onchoose={(id) => tell([id])} />{/key}
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big" disabled={busy} onclick={() => tell(round.pair!.map((g) => g.id))}>Both <kbd>B</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'none' })}>Neither <kbd>↑</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'unsure' })}><CircleHelp size={18} /> Can’t tell <kbd>↓</kbd></button>
      <button class="big ghost" disabled={busy || !game.done} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
    </div>
  {:else if round}
    <h1 class="ask">{odd ? `Which one isn’t ${game.name}?` : 'Where does it live?'}</h1>
    {#key round.place}
      <Field {game} {round} {picked} {borderline} {share} onpick={pick} {hear} />
    {/key}
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big" disabled={busy} onclick={() => say({ what: odd ? 'all' : 'none' })}>{odd ? 'They all belong' : 'None of these'} <kbd>↑</kbd></button>
      <button class="big" disabled={busy} onclick={() => say({ what: 'unsure' })}><CircleHelp size={18} /> Can’t tell <kbd>↓</kbd></button>
      {#if !odd}<button class={['big', { chosen: borderline }]} aria-pressed={borderline} disabled={busy || picked.length !== 1} onclick={() => (borderline = !borderline)}>Only just <kbd>B</kbd></button>{/if}
      <button class="big ghost" disabled={busy || !game.done} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
      <button class="primary big" disabled={busy || !picked.length} onclick={next}>{game.single ? 'It lives here' : 'Next'} <kbd>↵</kbd></button>
    </div>
  {:else}
    {#key game.id}{#if wander}<WanderResult {game} {hear} onsettled={(step, moved) => (done = { step, moved })} />{:else if vibe}<VibeResult {game} {hear} onsettled={(step, moved) => (done = { step, moved })} />{:else if split}<SplitResult {game} {hear} onsettled={(step, moved) => (done = { step, moved })} />{:else if check}<CheckResult {game} {hear} onsettled={(step, moved) => (done = { step, moved })} />{:else}<Proposal {game} {hear} onsettled={(step, moved) => (done = { step, moved })} />{/if}{/key}
  {/if}
</div>

{#if choosing}<SongPicker title="Which song has the feeling?" start="library" library onpick={(s) => { choosing = false; if ('track_id' in s.source) void start({ kind: 'vibe', genre_id: null, song_id: s.source.track_id }) }} onclose={() => (choosing = false)} />{/if}

<style>
  .games {
    height: 100%;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    max-width: 1200px;
    margin: 0 auto;
    padding: var(--s-6) var(--s-7) var(--s-8);
  }
  .games > :global(*) {
    flex-shrink: 0;
  }
  header,
  .acts {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .name {
    font-weight: 600;
  }
  .bar {
    flex: 1;
    display: flex;
    gap: var(--s-2);
    height: 4px;
  }
  .bar i {
    flex: 1;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
    transition: background-color var(--slow) var(--ease);
  }
  .bar .over {
    background: var(--text);
  }
  .bar .now {
    background: var(--muted);
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
  }
  .ask {
    text-align: center;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  section p {
    margin: var(--s-3) 0 var(--s-5);
  }
  .panels {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
    align-items: start;
    gap: var(--s-6);
  }
  .panels section {
    overflow: hidden;
    padding: 0 var(--s-6) var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  /* Of three, the one with the many genres stands beside the other two. */
  .panels section:nth-child(2):nth-last-child(2) { grid-row: span 2; }
  .ways {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s-6);
  }
  .bags {
    display: flex;
    flex-direction: column;
    align-items: start;
    justify-content: space-between;
    gap: var(--s-5);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .on {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
    margin-top: var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .on p {
    margin: var(--s-3) 0 0;
  }
  .on button {
    flex: none;
  }
  .bags p {
    margin: var(--s-3) 0 0;
  }
  .covers {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    margin: 0 calc(-1 * var(--s-6)) var(--s-6);
  }
  .places {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .place .muted {
    font-weight: 400;
  }
  .acts {
    justify-content: center;
    flex-wrap: wrap;
  }
  .chosen {
    background: var(--accent);
    color: var(--accent-text);
  }
  .done {
    display: grid;
    gap: var(--s-6);
  }
  .done .acts {
    justify-content: flex-start;
  }
  ul {
    display: grid;
    gap: var(--s-4);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    gap: var(--s-4);
    padding: var(--s-5) 0;
    border-top: 1px solid var(--border);
  }
  li h2 .muted {
    margin-left: var(--s-4);
    font-size: var(--t-3);
    font-weight: 400;
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
  }
  .row .muted {
    width: 160px;
  }
</style>
