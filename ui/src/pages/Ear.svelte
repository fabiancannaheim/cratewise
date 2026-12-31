<script lang="ts">
  // Your ear (D-108, D-111): first what to teach, then two songs, one question. What the answers say about Cratewise's guesses, and a
  // scale learned from them. No tempo or energy is shown with the songs: they would answer for the user.
  import { ArrowLeft, Equal, Plus, Undo2, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { fly } from 'svelte/transition'
  import { api, errorText } from '../lib/api'
  import { duration, plural } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { currentTime, play, player, seek, toggle, type Playing } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { startJob } from '../lib/sources.svelte'
  import { dim, limitChange, loadDims } from '../lib/space/dims.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'
  import Artwork from '../components/Artwork.svelte'
  import EarStart from '../components/EarStart.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import SongPicker from '../components/SongPicker.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import Waveform from '../components/Waveform.svelte'

  type Song = Playing & { title: string; start_s: number }
  type Side = 'left' | 'right'
  type About = { key: string; name: string; question: string; low: string; high: string; dim: string; shown: string; own: boolean }
  type Asked = { about: About; answers: number; enough: number; pair: Song[] | null; examples: Song[] }
  type Share = { right: number; of: number } | null
  type Result = {
    answers: number; same: number; clear: number; enough: number; used: boolean; ready: boolean
    learned: Share; today: Share; bpm: Share; energy: Share; you: Share
    better: 'yes' | 'no' | 'maybe' | 'unknown'
    unmeasured: number[]
    because: { key: string; r: number }[]
    high: Song[]; low: Song[]
    silent: number // songs that can't have a place yet
    examples: (Song & { place: number | null })[]
  }
  let { scale }: { /** Empty: choose one first. */ scale: string } = $props()
  const URL = $derived(`/api/ear/${scale}`)
  const FIRST = 30
  const STEADY = 100 // from so many answers the numbers hardly move
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  void loadDims()

  let asked = $state.raw<Asked | null>(null)
  let result = $state.raw<Result | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)
  let history = $state.raw<{ id: number; pair: Song[] }[]>([])

  async function load() {
    error = null
    try {
      asked = await api.get<Asked>(URL)
      if (asked.answers >= asked.enough) void look()
    } catch (e) {
      error = errorText(e)
    }
  }
  async function look() {
    try {
      result = await api.get<Result>(`${URL}/result`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => {
    if (scale) void load()
    const off = whenJobFinishes(() => {
      measuring = false
      if (scale && result) void look()
    })
    return () => {
      off()
      ui.deck = null
    }
  })

  const pair = $derived(asked?.pair ?? null)
  const about = $derived(asked?.about ?? null)
  const here = (s: Song) => player.track?.id === s.id
  // The waveforms on this page are the player: no second one below.
  $effect(() => {
    ui.deck = pair?.some(here) ? (player.track?.id ?? null) : null
  })
  const hear = (s: Song) => play(s, { startAt: s.start_s, list: () => undefined })

  async function say(answer: Side | 'same') {
    if (!pair || busy) return
    busy = true
    const [left, right] = pair
    try {
      const next = await api.post<Asked & { id: number }>(URL, { left: left.id, right: right.id, answer })
      history = [...history, { id: next.id, pair }]
      const sounded = (player.playing || player.loading) && pair.some(here)
      asked = next
      if (sounded && next.pair) hear(next.pair[0])
      if (next.answers >= next.enough && (!result?.ready || next.answers % 10 === 0)) void look()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  async function undo() {
    const last = history.at(-1)
    if (!last || !asked || busy) return
    busy = true
    try {
      await api.del(`${URL}/${last.id}`)
      history = history.slice(0, -1)
      asked = { ...asked, answers: asked.answers - 1, pair: last.pair }
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  // ---- songs the user is sure about (D-154)
  let choosing = $state(false)
  async function example(id: number, on: boolean) {
    try {
      const examples = await api.put<Song[]>(`${URL}/examples/${id}`, { on })
      if (asked) asked = { ...asked, examples }
      if (result?.ready) void look()
      if (!on) toast('No longer an example.', { action: { label: 'Undo', run: () => void example(id, true) } })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  let measuring = $state(false)
  async function measure() {
    if (!result) return
    measuring = true
    if (!(await startJob('analyze', { parts: true, track_ids: result.unmeasured }))) measuring = false
  }
  async function use(on: boolean) {
    busy = true
    try {
      await api.put(`${URL}/use`, { on })
      if (result) result = { ...result, used: on }
      void loadDims(true)
      toast(on ? `“${about?.shown}” is now an attribute of every song.` : `“${about?.shown}” is gone again. Your answers are kept.`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || typing(e) || e.altKey || !pair) return
    const k = e.key.toLowerCase()
    const on = e.target as HTMLElement
    if (e.ctrlKey || e.metaKey ? k !== 'z' : false) return
    if (k === ' ' && on.closest('button, a, [role="slider"]')) return // they do it themselves
    if (k.startsWith('arrow') && on.closest('[role="slider"]')) return
    if (k === 'z') void undo()
    else if (k === 'arrowleft') void say('left')
    else if (k === 'arrowright') void say('right')
    else if (k === 'arrowdown') void say('same')
    else if (k === '1') hear(pair[0])
    else if (k === '2') hear(pair[1])
    else if (k === ' ') {
      if (pair.some(here)) toggle()
      else hear(pair[0])
    } else return
    e.preventDefault() // the player bar listens for the same keys
  }

  // ---- in words
  const pct = (s: Share) => (s ? Math.round((100 * s.right) / s.of) : 0)
  const goal = $derived(asked && asked.answers >= asked.enough ? STEADY : (asked?.enough ?? 0))
  const left = $derived(goal - (asked?.answers ?? 0))
  /** Better than chance: only then is there anything to say about the user's taste. */
  const hears = $derived(!!result?.ready && pct(result.learned) >= 60)
  const rows = $derived(
    result?.ready
      ? ([
          ['You, when a pair came back', result.you, 'you'],
          ['Learned from your answers', result.learned, 'learned'],
          ['Cratewise’s guess today', result.today, ''],
          ['Only the energy', result.energy, ''],
          ['Only the tempo', result.bpm, ''],
        ] as [string, Share, string][]).filter(([, s]) => s)
      : [],
  )
  const verdict = $derived.by(() => {
    if (!result?.ready) return ''
    if (hears && !result.today) return 'It’s getting to know your ear'
    if (!hears) return 'It doesn’t hear what you hear yet'
    if (result.better === 'yes') return 'It knows your ear better than the guess today'
    if (result.better === 'no') return 'The guess today still knows your ear better'
    return result.better === 'maybe' ? 'Not clearly better than the guess today' : 'It’s getting to know your ear'
  })
  const top = $derived(limitChange(new URLSearchParams(), about?.dim ?? '', [0.9, Infinity]))
</script>

<svelte:window onkeydowncapture={keydown} />

<div class="ear">
  <header>
    <button class="ghost icon" aria-label="Back" title="Back" onclick={() => (scale ? navigate('ear') : window.history.back())}><ArrowLeft size={18} /></button>
    {#if pair || !scale}<span class="name">Teach{#if about}: {about.name}{/if}</span>{:else}<h1 class="name">Teach{#if about}: {about.name}{/if}</h1>{/if}
    {#if asked?.pair}
      <div class="bar" role="progressbar" aria-label="Answers" aria-valuemin={0} aria-valuemax={Math.max(goal, asked.answers)} aria-valuenow={asked.answers}><i style:width="{Math.min(100, (100 * asked.answers) / goal)}%"></i></div>
      <span class="num muted">{left <= 0 ? `${asked.answers} answers` : goal === STEADY ? `${left} more until it’s steady` : `${left} more until the first result`}</span>
    {/if}
    <a class="keep" href={href('settings', { to: 'answers' })}>Save my answers…</a>
  </header>

  {#if !scale}
    <EarStart first={FIRST} steady={STEADY} />
  {:else if error}
    <Loading {error} onretry={load} />
  {:else if !asked || !about}
    <Loading />
  {:else if !pair}
    <EmptyState title="Not enough songs yet" text="This needs at least 20 analyzed songs in your library.">
      <a class="button" href="#/jobs">Go to Activity</a>
    </EmptyState>
  {:else}
    <h1 class="ask">{about.question}</h1>
    <div class="pair">
      {#each pair as s, i (s.id)}
        {@const side = (['left', 'right'] as const)[i]}
        <section aria-label="Song {i + 1}" in:fly={{ y: 16, duration: calm ? 0 : 200 }}>
          <button class="cover" aria-label="{here(s) && player.playing ? 'Pause' : 'Listen to'} {s.title}" aria-keyshortcuts={String(i + 1)} onclick={() => hear(s)}>
            <Artwork trackId={s.id} size="fill" seed={s.artist} radius="var(--radius-lg)" />
            <span class="disc"><PlayIcon playing={here(s) && player.playing} size={26} /></span>
          </button>
          <div class="text">
            <b title={s.title}>{s.title}{s.mix ? ` (${s.mix})` : ''}</b>
            <span class="muted clip">{s.artist ?? 'Unknown artist'}</span>
            <Waveform trackId={s.id} duration={s.duration_s ?? 0} position={here(s) ? player.time : null} getPosition={currentTime} animate={here(s) && player.playing} height={56}
              onseek={(t) => (here(s) ? seek(t) : play(s, { startAt: t, list: () => undefined }))} />
            <span class="line muted num"><span>Listen <kbd>{i + 1}</kbd></span><span>{duration(s.duration_s)}</span></span>
            {#if here(s) && player.error}<p class="error">{player.error}</p>{/if}
          </div>
          <button class="primary big" disabled={busy} onclick={() => say(side)}>This one <kbd>{i ? '→' : '←'}</kbd></button>
        </section>
      {/each}
    </div>
    <div class="acts">
      <button class="big" disabled={busy} onclick={() => say('same')}><Equal size={18} /> Can’t say <kbd>↓</kbd></button>
      <button class="big ghost" disabled={busy || !history.length} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
    </div>

    <section class="sure" aria-label="Your examples">
      <div>
        <h2>Songs that are “{about.high}” for sure</h2>
        <p class="muted">{asked.examples.length ? 'Every second question has one of them.' : 'Name five to ten, from different corners of your music. Then Cratewise asks about songs like these too, not only about what you have most of.'}</p>
      </div>
      <div class="own">
        {#each asked.examples as s (s.id)}{@render small(s, true)}{/each}
        <button onclick={() => (choosing = true)}><Plus size={18} /> Add a song…</button>
      </div>
    </section>

    {#if result?.unmeasured.length}
      <p class="gap">
        <span>For {plural(result.unmeasured.length, 'song')} you compared, the rhythm was never measured. Cratewise learns more from your answers once it is.</span>
        <button disabled={measuring} onclick={measure}>{measuring ? 'Measuring…' : result.unmeasured.length === 1 ? 'Measure it' : 'Measure them'}</button>
      </p>
    {/if}
    {#if result?.ready}
      <section class="result" aria-label="Result">
        <div>
          <h2>{verdict}</h2>
          <p class="muted">How often each agrees with you. Tossing a coin gets 50 %. What was learned is only tested on answers it hasn’t seen.</p>
          <ul class="bars">
            {#each rows as [name, s, kind] (name)}
              <li class={kind}><span>{name}</span><span class="track"><i style:width="{pct(s)}%"></i></span><b class="num">{pct(s)} %</b><span class="muted num">{s!.right} of {s!.of}</span></li>
            {/each}
          </ul>
          {#if result.better === 'maybe' && result.clear >= 150}<p class="muted">More answers will hardly change this: a lead this small takes about a thousand to prove. You can stop here, and use whichever sounds right to you.</p>{/if}
          {#if result.clear < STEADY}<p class="muted">With {result.clear} clear answers this can still move a lot. From about {STEADY} it is steadier.</p>
          {:else if !hears}<p class="muted">What “{about.name}” means to you can’t be told from what Cratewise knows about your songs.</p>{/if}
          <div class="use">
            {#if result.used}
              <button class="primary" onclick={() => navigate('library', { dims: top.dims! })}>Show the top tenth in the Library</button>
              <button disabled={busy} onclick={() => use(false)}>Stop using it</button>
            {:else if hears}
              <button class="primary" disabled={busy} onclick={() => use(true)}>Use it for all my songs</button>
              <span class="muted">Adds “{about.shown}” to filters, columns and pictures. Nothing else changes.</span>
            {/if}
          </div>
        </div>
        {#if hears}<div>
          {#if result.because.length}
            <h2>“{about.name}”, to you, means</h2>
            <ul class="why">
              {#each result.because as w (w.key)}{@const end = w.r > 0 ? dim(w.key).high : dim(w.key).low}<li><b>{dim(w.key).name}</b>{end.toLowerCase() === dim(w.key).name.toLowerCase() ? '' : `: ${end}`}<span class="muted">, {Math.abs(w.r) > 0.6 ? 'strongly' : Math.abs(w.r) > 0.4 ? 'clearly' : 'a little'}</span></li>{/each}
            </ul>
          {/if}
          {#if result.silent}<p class="muted">{plural(result.silent, 'song')} can’t be in these lists yet: what your answers point to was never measured there. <a href={href('info')}>Measure all songs</a></p>{/if}
          {#each [[about.high, result.high], [about.low, result.low]] as [name, songs], i (i)}
            <h3><span class="muted">{i ? 'Least' : 'Most'}:</span> {name}</h3>
            <div class="covers">
              {#each songs as Song[] as s (s.id)}{@render small(s)}{/each}
            </div>
          {/each}
          {#if result.examples.length}
            <h3>Your own examples</h3>
            <ul class="places">
              {#each result.examples as s (s.id)}
                <li><span class="clip" title={s.title}>{s.title}</span>{#if s.place === null}<span class="muted">not measured yet</span>{:else}<span class="track plain"><i style:width="{100 * s.place}%"></i></span><span class="muted num">above {Math.round(100 * s.place)} %</span>{/if}</li>
              {/each}
            </ul>
            <p class="muted">They should lie high. If they don’t, Cratewise hasn’t understood yet what you mean.</p>
          {/if}
        </div>{/if}
      </section>
    {:else if !result && asked.answers >= asked.enough}
      <p class="how" role="status">Looking at what your answers say…</p>
    {:else}
      <p class="how">
        Go by feel, not by what the song is called. After {asked.enough} answers you see whether Cratewise can learn it from you{#if !about.own}, and how often its guess today agrees with you{/if}.
        Now and then a pair comes back, to see how steady the answer itself is. <a href={href('ear')}>Teach something else</a>
      </p>
    {/if}
  {/if}
</div>

{#snippet small(s: Song, mine = false)}
  <div class={['one', { mine }]}>
    <PlayCover trackId={s.id} seed={s.artist} size={40} name={s.title} on={here(s) && player.playing} onclick={() => hear(s)} />
    <span><b class="clip" title={s.title}>{s.title}</b><span class="muted clip">{s.artist ?? 'Unknown artist'}</span></span>
    {#if mine}<button class="icon ghost" aria-label="{s.title} is no example" title="Not an example" onclick={() => example(s.id, false)}><X size={18} /></button>{/if}
  </div>
{/snippet}
{#if choosing}<SongPicker title="Which song is “{about?.high}” for sure?" start="library" library onpick={(s) => { choosing = false; if ('track_id' in s.source) void example(s.source.track_id, true) }} onclose={() => (choosing = false)} />{/if}

<style>
  .sure {
    display: grid;
    gap: var(--s-5);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .sure p { margin: 0; }
  .own {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-5);
  }
  .one.mine { max-width: 260px; }
  .places {
    display: grid;
    gap: var(--s-3);
    margin-bottom: var(--s-4);
    font-size: var(--t-2);
  }
  .places li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 100px 84px;
    align-items: center;
    gap: var(--s-4);
  }
  .track.plain::after { content: none; }
  .keep {
    margin-left: auto;
    white-space: nowrap;
  }
  .ear {
    height: 100%;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    max-width: 1200px;
    margin: 0 auto;
    padding: var(--s-6) var(--s-7) var(--s-8);
  }
  .ear > :global(*) {
    flex-shrink: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
  }
  .name {
    font-weight: 600;
  }
  header .muted {
    font-size: var(--t-2);
  }
  .bar {
    flex: 1;
    height: 4px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .bar i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--text);
    transition: width var(--slow) var(--ease);
  }
  h1 {
    margin: 0;
    font-size: var(--t-3);
  }
  .ask {
    font-size: var(--t-6);
    text-align: center;
  }
  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-7);
  }
  .pair section {
    display: grid;
    grid-template-columns: 160px minmax(0, 1fr);
    gap: var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .cover {
    position: relative;
    align-self: start;
    width: 100%;
    height: auto;
    padding: 0;
    background: none;
    border-radius: var(--radius-lg);
  }
  .disc {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    width: 60px;
    height: 60px;
    margin: auto;
    border-radius: var(--r-full);
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0.86;
  }
  .cover:hover .disc {
    opacity: 1;
  }
  .text {
    display: grid;
    align-content: start;
    gap: var(--s-3);
    min-width: 0;
  }
  .text b {
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    font-size: var(--t-4);
    overflow-wrap: anywhere;
  }
  .line {
    display: flex;
    justify-content: space-between;
    font-size: var(--t-2);
  }
  .pair .primary {
    grid-column: 1 / -1;
  }
  .acts {
    display: flex;
    justify-content: center;
    gap: var(--s-4);
  }
  .how {
    max-width: 720px;
    margin: var(--s-4) auto 0;
    color: var(--muted);
    text-align: center;
  }
  .gap {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: var(--s-5);
    margin: var(--s-6) 0;
    color: var(--muted);
  }
  .result {
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
    gap: var(--s-8);
    padding-top: var(--s-6);
    border-top: 1px solid var(--border);
  }
  h2 {
    margin: 0 0 var(--s-3);
    font-size: var(--t-4);
  }
  h3 {
    margin: var(--s-6) 0 var(--s-3);
  }
  .result p {
    margin: 0;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .bars {
    display: grid;
    gap: var(--s-4);
    margin: var(--s-6) 0;
  }
  .bars li {
    display: grid;
    grid-template-columns: 200px minmax(0, 1fr) 52px 76px;
    align-items: center;
    gap: var(--s-4);
  }
  .bars b {
    text-align: right;
  }
  .track {
    position: relative;
    height: 12px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .track::after {
    content: '';
    position: absolute;
    inset: calc(-1 * var(--s-2)) auto calc(-1 * var(--s-2)) 50%;
    border-left: 1px dashed var(--muted);
  }
  .track i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--faint);
    transition: width var(--slow) var(--ease);
  }
  .learned .track i {
    background: var(--accent);
  }
  .you .track i {
    background: var(--text);
  }
  .use {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
    margin-top: var(--s-6);
  }
  .use .muted {
    font-size: var(--t-2);
  }
  .why {
    display: grid;
    gap: var(--s-3);
  }
  .covers {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--s-4);
  }
  .one {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-width: 0;
    font-size: var(--t-2);
  }
  .one > span {
    display: grid;
    min-width: 0;
  }
  /* Two lines in both cards, or the buttons don't line up. */
  .pair .text > b {
    min-height: 2lh;
  }
</style>
