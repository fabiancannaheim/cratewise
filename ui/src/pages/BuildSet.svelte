<script lang="ts">
  // Build a DJ set (M36): settings on the left, the draft on the right. Every change of a setting
  // makes a new draft; what the user chose by hand stays.
  import { onDestroy } from 'svelte'
  import { ArrowDown, ArrowDownToLine, ArrowLeft, ArrowUp, ArrowUpToLine, Ban, Ellipsis, Headphones, ListMusic, ListPlus, Pin, RefreshCw, Replace, Shuffle, TriangleAlert, Undo2, Plane } from '@lucide/svelte'
  import { api, errorText, type Playlist } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import * as f from '../lib/format'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import { getReady } from '../lib/mix.svelte'
  import { fromList, play, player, toggle } from '../lib/player.svelte'
  import { createPlaylist } from '../lib/playlists'
  import { navigate, route } from '../lib/router.svelte'
  import { another, build, draft, from, ids, move, never, putIn, ready, settingsChanged, take, toggleKeep, undo, wish, type Fit, type SetSong, type Shape, type Source, type Why } from '../lib/setdraft.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import EnergyMeter from '../components/EnergyMeter.svelte'
  import KeyChip from '../components/KeyChip.svelte'
  import Loading from '../components/Loading.svelte'
  import Menu, { below, type MenuItem } from '../components/Menu.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import Select from '../components/Select.svelte'
  import Transitions from '../components/Transitions.svelte'
  import SetFlow from '../components/charts/SetFlow.svelte'

  const SHAPES: { id: Shape; name: string; what: string }[] = [
    { id: 'peak', name: 'Peak', what: 'Up to a peak, then down again' },
    { id: 'build', name: 'Rise', what: 'From calm to intense' },
    { id: 'wind', name: 'Wind down', what: 'From intense to calm' },
    { id: 'smooth', name: 'Smooth', what: 'Best transitions, wherever the energy goes' },
  ]
  const SOURCES: { id: Source; name: string }[] = [
    { id: 'library', name: 'All music' },
    { id: 'genre', name: 'A genre' },
    { id: 'playlist', name: 'A playlist' },
  ]
  const WHY: Record<Why, string> = {
    unused: 'fit, but not needed',
    ban: 'never in this set',
    copy: 'another copy or edit of a song',
    tempo: 'outside the tempo range',
    no_tempo: 'tempo not known yet',
    short: 'shorter than 45 seconds',
    long: 'longer than 20 minutes',
  }

  const s = $derived(draft.settings)
  let lists = $state<Playlist[]>([])
  api.get<Playlist[]>('/api/playlists').then((l) => (lists = l)).catch(() => {})
  loadGenres().catch(() => {})
  const asked = Number(route.params.get('playlist')) || null
  if (asked && !(draft.settings.source === 'playlist' && draft.settings.source_id === asked)) from('playlist', asked)

  let later: ReturnType<typeof setTimeout> | undefined
  $effect(() => {
    void JSON.stringify(draft.settings)
    if ((draft.built && !settingsChanged()) || !ready()) return
    later = setTimeout(() => void build(), 250)
    return () => clearTimeout(later)
  })
  /** An empty or impossible number keeps the last good one. */
  function number(e: Event, low: number, high: number): number | undefined {
    const box = e.currentTarget as HTMLInputElement
    const v = box.valueAsNumber
    return v >= low && v <= high ? v : undefined
  }
  function tempo(which: 'bpm_min' | 'bpm_max', e: Event) {
    const box = e.currentTarget as HTMLInputElement
    if (!box.value) draft.settings[which] = null
    else draft.settings[which] = number(e, 40, 250) ?? draft.settings[which]
  }
  const twisted = $derived(!!s.bpm_min && !!s.bpm_max && s.bpm_min > s.bpm_max)

  const songs = $derived(draft.built?.songs ?? [])
  const hard = $derived(songs.filter((x) => x.hard.length).length)
  const points = $derived(
    songs.map(({ track: t }, i) => ({ position: i, label: `${t.artist} – ${t.title}`, trackId: t.id, bpm: t.bpm ?? null, key: t.key_camelot ?? null, energy: t.energy ?? null })),
  )
  let leftOpen = $state(false) // up to 300 rows: only drawn when looked at
  const left = $derived(Object.entries(draft.built?.left_out ?? {}) as [Why, number][])

  /** For buttons: the original and a remix can both be in a set. */
  const called = (t: { title: string; mix: string | null }) => (t.mix ? `${t.title}, ${t.mix}` : t.title)
  const playing = (id: number) => player.track?.id === id && player.playing
  function listen(t: SetSong['track'], list: SetSong['track'][]) {
    if (player.track?.id === t.id) toggle()
    else play(t, { list: fromList(list) })
  }
  const all = $derived(songs.map((x) => x.track))
  // The set has stood for a moment: its transitions get ready to be heard.
  const standing = $derived(all.map((t) => t.id).join())
  $effect(() => {
    if (!standing) return
    const timer = setTimeout(() => getReady(all), 3000)
    return () => clearTimeout(timer)
  })
  onDestroy(() => getReady([])) // nobody will ask for them now

  /** What stands out in the step from the song before. */
  function step(i: number): string {
    const [a, b] = [songs[i - 1]?.track, songs[i].track]
    const out = songs[i].hard.includes('key') ? ['keys clash'] : []
    if (a?.bpm && b.bpm && Math.round(a.bpm) !== Math.round(b.bpm)) {
      const d = Math.round(b.bpm) - Math.round(a.bpm)
      out.push(`${d > 0 ? '+' : '−'}${Math.abs(d)} BPM`)
    }
    return out.join(', ')
  }

  // Other songs for a place, or a bridge before it.
  let open = $state<{ id: number; bridge: boolean } | null>(null)
  let found = $state<Fit[] | null>(null)
  async function look(place: number, bridge: boolean) {
    const id = songs[place].track.id
    if (open?.id === id && open.bridge === bridge) return void (open = null)
    open = { id, bridge }
    found = null
    try {
      const got = await api.post<Fit[]>('/api/sets/fits', { wish: wish(), track_ids: ids(), place, bridge })
      if (open?.id === id && open.bridge === bridge) found = got
    } catch (e) {
      draft.error = errorText(e)
      open = null
    }
  }
  async function choose(place: number, t: Fit) {
    const bridge = open!.bridge
    open = null
    await take(place, t, bridge)
  }

  let hearing = $state<number | null>(null)
  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  function more(e: MouseEvent, i: number) {
    const last = songs.length - 1
    const id = songs[i].track.id
    menu = {
      ...below(e),
      items: [
        { label: 'Hear the transition into it', icon: Headphones, onclick: () => (hearing = i - 1), disabled: i === 0 },
        { label: 'Play it first', icon: ArrowUpToLine, onclick: () => move(i, 0), disabled: i === 0 },
        { label: 'Play it last', icon: ArrowDownToLine, onclick: () => move(i, last), disabled: i === last },
        { label: 'One earlier', icon: ArrowUp, onclick: () => move(i, i - 1), disabled: i === 0 },
        { label: 'One later', icon: ArrowDown, onclick: () => move(i, i + 1), disabled: i === last },
        'separator',
        { label: 'Never in this set', icon: Ban, onclick: () => never(id), danger: true },
      ],
    }
  }

  async function use() {
    const where = s.source === 'playlist' ? lists.find((l) => l.id === s.source_id)?.name : s.source === 'genre' ? genreState.byId.get(s.source_id ?? 0)?.name : null
    const name = await ask({
      title: 'Save the set as a playlist',
      text: 'It becomes one of your own playlists. You can still change it there, and export it to a USB stick.',
      action: 'Save',
      input: { label: 'Name', value: `${where ? `${where}, ` : 'Set, '}${Math.round((draft.built?.seconds ?? 0) / 60)} min` },
    })
    if (name) await createPlaylist(name, { track_ids: ids() }, true)
  }
</script>

{#snippet facts(t: SetSong['track'])}
  <span class="num bpm">{t.bpm ? f.bpm(t.bpm) : ''}</span>
  <span class="key">{#if t.key_camelot}<KeyChip code={t.key_camelot} size="sm" />{/if}</span>
  <span class="energy">{#if t.energy != null}<EnergyMeter value={t.energy} />{/if}</span>
{/snippet}
{#snippet name(t: SetSong['track'])}
  <span class="what"><span class="clip"><b>{t.title}</b>{#if t.mix}{' '}<span class="muted">{t.mix}</span>{/if}</span><span class="clip muted">{t.artist}</span></span>
{/snippet}

<div class="set">
  <div class="choose">
    <a class="button ghost back" href="#/playlists"><ArrowLeft size={16} /> Playlists</a>
    <h1>Build a set</h1>
    <div class="field">
      <span id="from">Songs from</span>
      <div class="seg" role="group" aria-labelledby="from">
        {#each SOURCES as x (x.id)}<button aria-pressed={s.source === x.id} onclick={() => s.source !== x.id && from(x.id, null)}>{x.name}</button>{/each}
      </div>
      {#if s.source === 'playlist'}
        <Select label="Playlist" wide filter={lists.length > 12} placeholder="Choose a playlist" value={String(s.source_id ?? '')} onchange={(v) => from('playlist', Number(v))} options={lists.map((l) => ({ value: String(l.id), label: l.name, hint: f.count(l.track_count) }))} />
      {:else if s.source === 'genre'}
        <Select label="Genre" wide filter placeholder="Choose a genre" value={String(s.source_id ?? '')} onchange={(v) => from('genre', Number(v))} options={(genreState.tree?.nodes ?? []).filter((n) => n.tracks).map((n) => ({ value: String(n.id), label: n.name, hint: f.count(n.tracks) }))} />
      {/if}
    </div>
    <div class="pair">
      <label class="field">Length, minutes<input type="number" min="10" max="720" step="5" value={s.minutes} oninput={(e) => (draft.settings.minutes = number(e, 10, 720) ?? s.minutes)} /></label>
      <label class="field">Per song, minutes<input type="number" min="1" max="20" step="0.5" value={s.per_song} oninput={(e) => (draft.settings.per_song = number(e, 1, 20) ?? s.per_song)} /></label>
    </div>
    <div class="pair">
      <label class="field">Slowest BPM<input type="number" min="40" max="250" placeholder="Any" value={s.bpm_min} oninput={(e) => tempo('bpm_min', e)} /></label>
      <label class="field">Fastest BPM<input type="number" min="40" max="250" placeholder="Any" value={s.bpm_max} oninput={(e) => tempo('bpm_max', e)} /></label>
    </div>
    {#if twisted}<p class="bad" role="alert">The slowest tempo is above the fastest one.</p>{/if}
    <fieldset>
      <legend>Energy</legend>
      {#each SHAPES as x (x.id)}
        <label class={['shape', { on: s.shape === x.id }]}>
          <input type="radio" name="shape" value={x.id} bind:group={draft.settings.shape} />
          <span><b>{x.name}</b><span class="muted">{x.what}</span></span>
        </label>
      {/each}
    </fieldset>
    <p class="muted small">Cratewise knows tempo, key, energy and sound. It doesn't know your crowd, and it can't hear when two vocals clash. Take this as a first draft.</p>
  </div>

  <div class="result" aria-busy={draft.busy}>
    {#if draft.error && !twisted}
      <Loading error={draft.error} onretry={() => build()} />
    {:else if !ready()}
      <EmptyState icon={ListMusic} title="Where should the songs come from?" text={s.source === 'genre' ? 'Choose a genre on the left.' : 'Choose a playlist on the left.'} />
    {:else if !draft.built}
      <Loading rows={8} />
    {:else}
      <header>
        <div class="sum" role="status">
          {#if songs.length}
            <h2 class="num">{f.plural(songs.length, 'song')}, {Math.round(draft.built.seconds / 60)} minutes</h2>
            <p class={['num', hard ? 'tone-warn' : 'muted']}>{hard ? f.plural(hard, 'hard transition') : 'No hard transitions'}{#if !draft.built.enough}<span class="muted">{' · '}Not enough songs for the full length</span>{/if}</p>
          {:else}<h2>No set yet</h2>{/if}
        </div>
        <button class="icon" title="Undo" aria-label="Undo" disabled={!draft.past.length} onclick={() => ((open = null), undo())}><Undo2 size={18} /></button>
        <button disabled={songs.length < 2} onclick={() => navigate('flight')}><Plane size={16} /> Flight</button>
        <button disabled={songs.length < 2} onclick={() => (hearing = 0)}><Headphones size={16} /> Hear the transitions</button>
        <button disabled={draft.busy || !songs.length} title="Songs you kept stay" onclick={() => ((open = null), another())}><Shuffle size={16} /> Another draft</button>
        <button class="primary" disabled={draft.busy || !songs.length} onclick={use}>Use this…</button>
      </header>
      {#if !songs.length}
        <EmptyState icon={ListMusic} title="Not enough songs fit" text="Try a wider tempo range, or songs from another place." />
      {:else}
        <SetFlow {points} onpick={(p) => listen(songs[p.position].track, all)} />
        <ol aria-label="The set">
          {#each songs as { track: t, start_s, hard: why }, i (t.id)}
            {@const kept = draft.keep.includes(t.id)}
            <li>
              {#if why.length}
                <div class="step"><TriangleAlert size={15} /><span>Hard transition: {step(i)}</span><button class="small" onclick={() => (hearing = i - 1)}><Headphones size={15} /> Hear it</button><button class="small" aria-expanded={open?.id === t.id && open.bridge} onclick={() => look(i, true)}>Find a bridge</button></div>
                {#if open?.id === t.id && open.bridge}{@render others(i)}{/if}
              {/if}
              <div class={['song', { kept }]}>
                <span class="num at">{f.duration(start_s)}</span>
                <PlayCover name={called(t)} trackId={t.id} seed={t.artist} size={40} on={playing(t.id)} onclick={() => listen(t, all)} />
                {@render name(t)}
                <span class="muted small change">{why.length ? '' : i ? step(i) : ''}</span>
                {#if i && !why.length}<button class="small" title="Hear both songs play together" onclick={() => (hearing = i - 1)}><Headphones size={15} /> Hear it<span class="sr-only">: into {called(t)}</span></button>{/if}
                {@render facts(t)}
                <button class={['icon ghost', { on: kept }]} aria-pressed={kept} title={kept ? 'Stays in the set. Click to let go' : 'Keep it here'} aria-label="Keep {called(t)}" onclick={() => toggleKeep(t.id)}><Pin size={17} /></button>
                <button class="icon ghost" title="Another song here" aria-label="Another song instead of {called(t)}" aria-expanded={open?.id === t.id && !open.bridge} onclick={() => look(i, false)}><Replace size={17} /></button>
                <button class="icon ghost" aria-haspopup="menu" title="More" aria-label="More for {called(t)}" onclick={(e) => more(e, i)}><Ellipsis size={17} /></button>
              </div>
              {#if open?.id === t.id && !open.bridge}{@render others(i)}{/if}
            </li>
          {/each}
        </ol>
      {/if}
      {#if left.length}
        <details bind:open={leftOpen}>
          <summary>Left out: {f.plural(left.reduce((n, [, c]) => n + c, 0), 'song')}</summary>
          <ul class="why">{#each left as [why, n] (why)}<li><b class="num">{f.count(n)}</b> {WHY[why]}</li>{/each}</ul>
          <ul class="left" aria-label="Songs left out">
            {#each leftOpen ? draft.built.left_out_songs : [] as t (t.id)}
              <li>
                <PlayCover name={called(t)} trackId={t.id} seed={t.artist} size={32} on={playing(t.id)} onclick={() => listen(t, [t])} />
                {@render name(t)}
                <span class="muted small">{WHY[t.why]}</span>
                {@render facts(t)}
                <button class="small" onclick={() => putIn(t.id)}><ListPlus size={15} /> Put in<span class="sr-only"> {called(t)}</span></button>
              </li>
            {/each}
          </ul>
        </details>
      {/if}
    {/if}
  </div>
</div>
{#if hearing !== null}<Transitions songs={all} start={hearing} onclose={() => (hearing = null)} />{/if}
{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}

{#snippet others(i: number)}
  <div class="others">
    {#if !found}<Loading rows={3} />
    {:else if !found.length}<p class="muted">{open?.bridge ? 'No song in your library makes both steps easy.' : 'No other song fits the settings.'}</p>
    {:else}
      <ul aria-label={open?.bridge ? 'Songs in between' : 'Other songs for this place'}>
        {#each found as t (t.id)}
          <li>
            <PlayCover name={called(t)} trackId={t.id} seed={t.artist} size={32} on={playing(t.id)} onclick={() => listen(t, [t])} />
            {@render name(t)}
            <span class="small tone-warn">{t.hard_before.length ? 'hard into it' : ''}{t.hard_before.length && t.hard_after.length ? ', ' : ''}{t.hard_after.length ? 'hard out of it' : ''}</span>
            {@render facts(t)}
            <button class="small primary" onclick={() => choose(i, t)}>{#if open?.bridge}<ListPlus size={15} /> Put in{:else}<RefreshCw size={15} /> Take{/if}<span class="sr-only"> {called(t)}</span></button>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
{/snippet}

<style>
  .set {
    height: 100%;
    display: grid;
    grid-template-columns: minmax(17rem, 21rem) minmax(0, 1fr);
  }
  .choose {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    padding: var(--s-6) var(--s-7) var(--s-7);
    background: var(--surface);
    overflow: auto;
  }
  .choose > * {
    flex-shrink: 0;
    margin: 0;
  }
  .back {
    align-self: flex-start;
    margin-left: calc(-1 * var(--s-5));
  }
  .field {
    display: grid;
    gap: var(--s-3);
    min-width: 0;
  }
  .field .seg {
    justify-self: start;
  }
  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-5);
  }
  .pair input {
    width: 100%;
  }
  fieldset {
    display: grid;
    gap: var(--s-2);
    padding: 0;
    border: 0;
  }
  legend {
    padding: 0;
    margin-bottom: var(--s-3);
  }
  .shape {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) var(--s-4);
    border-radius: var(--radius);
    cursor: pointer;
  }
  .shape:hover {
    background: var(--surface-2);
  }
  .shape.on {
    background: var(--accent-row);
  }
  .shape > span {
    display: grid;
  }
  .shape .muted,
  .small {
    font-size: var(--t-2);
  }
  .bad {
    color: var(--bad);
    font-size: var(--t-2);
  }
  .result {
    container-type: inline-size;
    padding: var(--s-6) var(--s-7) var(--s-8);
    overflow: auto;
  }
  header {
    position: sticky;
    top: calc(-1 * var(--s-6));
    z-index: 3;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-5);
    padding: var(--s-4) 0;
    background: var(--bg);
  }
  .sum {
    flex: 1 1 15rem;
    min-width: 0;
  }
  h2,
  .sum p {
    margin: 0;
  }
  ol,
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  ol {
    margin-top: var(--s-5);
  }
  .song,
  .left li,
  .others li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--row);
    padding: var(--s-2) var(--s-4);
    border-radius: var(--radius);
  }
  .song:hover,
  .left li:hover {
    background: var(--surface-2);
  }
  .song .on {
    color: var(--accent);
  }
  .at {
    width: 4rem;
    text-align: right;
    color: var(--muted);
    font-size: var(--t-2);
  }
  .what {
    flex: 1;
    display: grid;
    min-width: 0;
    font-size: var(--t-2);
  }
  .what b {
    font-size: var(--t-3);
    font-weight: 600;
  }
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .bpm {
    width: 3.2rem;
    text-align: right;
    font-size: var(--t-2);
  }
  .key {
    width: 2.6rem;
  }
  .energy {
    width: 2.6rem;
  }
  @container (max-width: 640px) {
    .song .energy,
    .song .change,
    .left .energy,
    .others .energy {
      display: none;
    }
    .song {
      flex-wrap: wrap;
      justify-content: flex-end;
    }
    .song .what {
      min-width: calc(100% - 9rem);
    }
  }
  .step {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin-left: var(--s-9);
    padding: var(--s-2) var(--s-4);
    color: var(--warn);
    font-size: var(--t-2);
  }
  .others {
    margin: var(--s-2) 0 var(--s-4) var(--s-9);
    padding: var(--s-3);
    border-radius: var(--radius);
    background: var(--surface);
  }
  .others p {
    margin: var(--s-3);
  }
  details {
    margin-top: var(--s-7);
  }
  summary {
    min-height: var(--control);
    font-weight: 600;
    cursor: pointer;
  }
  .why {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2) var(--s-6);
    margin-bottom: var(--s-4);
    color: var(--muted);
    font-size: var(--t-2);
  }
  .left li {
    content-visibility: auto;
    contain-intrinsic-height: auto var(--row);
  }
</style>
