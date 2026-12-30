<script lang="ts">
  // Set cues (M34, PLAN_CUES.md 3): one song at a time. The large waveform runs past a line in the
  // middle; A to H set a hot cue there, or jump to the one that is set.
  import { ArrowLeft, AudioWaveform, ChevronLeft, ChevronRight, Download, Grid2x2, Magnet, Minus, Plus, Repeat, TriangleAlert, Undo2, X } from '@lucide/svelte'
  import { onMount, tick } from 'svelte'
  import { api, ApiError, errorText, type TrackDetail } from '../lib/api'
  import { COLORS, counts, css, LETTERS, loadBeats, PARTS, loopEnd, LOOPS, NAMES, nearest, order, queue, same, suggest, type Beats, type Color, type Cue } from '../lib/cues.svelte'
  import { currentTime, load as loadSong, pause, player, resume, seek, toggle, type Playing } from '../lib/player.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { duration as fmt } from '../lib/format'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'
  import Artwork from '../components/Artwork.svelte'
  import KeyChip from '../components/KeyChip.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import Volume from '../components/Volume.svelte'
  import Waveform from '../components/Waveform.svelte'
  import BigWave from '../components/cues/BigWave.svelte'
  import Moments, { type Stretch } from '../components/cues/Moments.svelte'
  import SaveLoop from '../components/cues/SaveLoop.svelte'
  import PartsStrip from '../components/cues/PartsStrip.svelte'
  import GridEditor from '../components/cues/GridEditor.svelte'
  import { beatsOf, mainBpm, type Section } from '../lib/grid'

  const of = $derived(Number(route.params.get('of')) || 0)
  let song = $state<TrackDetail | null>(null)
  let data = $state.raw<Beats | null>(null)
  let cues = $state.raw<Cue[]>([])
  let chosen = $state.raw<Cue | null>(null)
  let error = $state<string | null>(null)
  let snap = $state(true)
  let length = $state(4)
  let zoom = $state(8)
  /** The loop that is running, if one was started. */
  let looping = $state.raw<Cue | null>(null)
  let saving = $state.raw<Cue | null>(null)
  /** What songs with a similar moment can be looked for with, the best first. */
  let similar = $state.raw<Stretch[] | null>(null)

  const list = queue()
  const at = $derived(list.indexOf(of))
  const mine = $derived(player.track?.id === of)
  const position = $derived(mine ? player.time : 0)
  const now = () => (player.track?.id === of ? currentTime() : 0)
  const hot = $derived(Array.from({ length: 8 }, (_, i) => cues.find((c) => c.slot === i) ?? null))
  const ideas = $derived(data ? suggest(data, cues) : [])
  /** One tempo, or from the slowest to the fastest. */
  const tempos = $derived.by(() => {
    const all = data?.sections.map((s) => s[1]) ?? []
    const show = (n: number) => n.toFixed(Math.round(n * 100) % 100 ? 2 : 0)
    const [a, b] = [show(Math.min(...all)), show(Math.max(...all))]
    return all.length < 2 || a === b ? show(data?.bpm ?? 0) : `${a} to ${b}`
  })
  const points = $derived(cues.filter((c) => c.kind === 'memory'))

  // ------------------------------------------------------------------ loading

  /** Left: a song that arrives now must not go into the player any more, it plays for the next page. */
  let left = false
  async function open(id: number) {
    error = null
    song = null
    data = null
    cues = []
    chosen = looping = null
    past = []
    editing = null
    stale = []
    try {
      const [t, c] = await Promise.all([api.get<TrackDetail>(`/api/tracks/${id}`), api.get<{ cues: Cue[] }>(`/api/tracks/${id}/cues`)])
      if (left || id !== of) return
      song = t
      cues = c.cues
      server = { cues: c.cues, failed: 0 }
      loadSong(t as unknown as Playing)
      const d = await loadBeats(id)
      if (left || id !== of) return
      data = d
      snap = d.sure
    } catch (e) {
      if (id === of) error = errorText(e)
    }
  }
  $effect(() => {
    const id = of
    open(id)
  })
  // This page is the player for its song.
  $effect(() => {
    ui.deck = of
    return () => (ui.deck = null)
  })
  onMount(() => () => {
    left = true
    pause()
  })

  // ------------------------------------------------------------------ saving and undo

  /** What the server has for this song. Its own object per song: a late answer stays with its song. */
  let server: { cues: Cue[]; failed: number } = { cues: [], failed: 0 }
  let past = $state.raw<Cue[][]>([])
  let last: Promise<void> = Promise.resolve()

  /** Shown at once, saved behind it, one change after the other. */
  function change(next: Cue[], undoable = true) {
    if (undoable) past = [...past, cues]
    cues = order(next)
    const id = of
    const want = cues
    const base = server
    const failed = base.failed
    last = last.then(async () => {
      if (base.failed !== failed) return // made on top of a change that was taken back
      try {
        const r = await api.put<{ cues: Cue[] }>(`/api/tracks/${id}/cues`, { cues: want, was: base.cues })
        base.cues = r.cues
        counts.of[id] = r.cues.length
      } catch (e) {
        toast(e instanceof ApiError ? e.message : errorText(e), { tone: 'error' })
        if (base === server) {
          base.cues = (await api.get<{ cues: Cue[] }>(`/api/tracks/${id}/cues`).catch(() => base)).cues
          base.failed++
          if (base !== server) return
          cues = base.cues
          past = []
          chosen = looping = null
        }
      }
    })
  }
  function undo() {
    if (!past.length) return
    const before = past[past.length - 1]
    past = past.slice(0, -1)
    chosen = looping = null
    change(before, false)
  }

  // ------------------------------------------------------------------ the beat grid

  /** While the grid is being corrected: how it was before. */
  let editing = $state.raw<{ id: number; sections: Section[] | null; beats: Beats['beats'] } | null>(null)
  let finding = $state(false)
  let wide = 8
  let editor = $state<GridEditor>()
  /** Cues that stood on the old beats, and where they would be on the new ones. */
  let stale = $state.raw<{ old: Cue; next: Cue }[]>([])
  /** What the server has: null as long as nothing is set by hand. */
  let saved: { sections: Section[] | null; failed: number; again: boolean } = { sections: null, failed: 0, again: false }

  function openGrid() {
    if (!data || editing) return
    chosen = looping = null
    stale = []
    const hand = data.grid === 'hand' ? data.sections : null
    saved = { sections: hand, failed: 0, again: false }
    editing = { id: of, sections: hand, beats: data.beats }
    // Close enough to see where a kick starts.
    wide = zoom
    zoom = Math.min(zoom, 4)
    // Nothing found: something to start from, saved with the first change.
    if (!data.sections.length) {
      const first: Section[] = [[0, data.bpm || 120, 1]]
      data = { ...data, sections: first, beats: beatsOf(first, data.seconds) }
    }
  }
  /** Shown at once, saved behind it. Null: back to the grid that is found. */
  function setGrid(next: Section[] | null): Promise<void> {
    const id = of
    if (next && data) data = { ...data, sections: next, beats: beatsOf(next, data.seconds), bpm: mainBpm(next, data.seconds), grid: 'hand', sure: true }
    const base = saved
    const failed = base.failed
    return (last = last.then(async () => {
      if (base.failed !== failed) return
      try {
        const r = await api.put<{ sections: Section[] | null; again: boolean }>(`/api/tracks/${id}/grid`, { sections: next, was: base.sections })
        base.sections = r.sections
        base.again = r.again
      } catch (e) {
        base.failed++
        toast(errorText(e), { tone: 'error' })
        if (id === of) void open(id)
      }
    }))
  }
  async function reload(id: number) {
    finding = true
    try {
      const d = await loadBeats(id)
      if (!left && id === of) {
        data = d
        snap = d.sure
      }
    } catch (e) {
      if (id === of) toast(errorText(e), { tone: 'error' })
    } finally {
      finding = false
    }
  }
  async function foundGrid() {
    const id = of
    await setGrid(null)
    await reload(id)
  }
  async function closeGrid() {
    const was = editing
    if (!was || !data) return
    editing = null
    zoom = Math.max(zoom, wide)
    const beats = data.beats
    await last
    if (JSON.stringify(saved.sections) === JSON.stringify(was.sections)) return
    stale = beats.length && was.beats.length ? moved(was.beats, beats) : []
    toast('Beat grid saved. It goes onto the USB stick with the next export.', {
      action: { label: 'Undo', run: () => void takeBack(was.id, saved.sections, was.sections) },
      timeout: 12000,
    })
    // What was measured with the old beats, again; without a word if something else is running.
    if (saved.again) void api.post('/api/jobs', { kind: 'analyze', params: { parts: true, track_ids: [was.id] } }).catch(() => undefined)
    await reload(was.id) // the parts of the song follow the new bars
  }
  /** From the message, maybe when another song is open already. */
  async function takeBack(id: number, now: Section[] | null, before: Section[] | null) {
    try {
      await api.put(`/api/tracks/${id}/grid`, { sections: before, was: now })
      stale = []
      if (id === of && !left) await reload(id)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  function moved(old: Beats['beats'], next: Beats['beats']) {
    const on = (beats: Beats['beats'], ms: number) => { const i = nearest(beats, ms); return Math.abs(beats[i][0] - ms) <= 2 ? i : -1 }
    return cues.flatMap((c) => {
      if (on(old, c.time_ms) < 0 || on(next, c.time_ms) >= 0) return []
      const time_ms = next[nearest(next, c.time_ms)][0]
      const end_ms = c.end_ms === null ? null : c.beats && data ? loopEnd({ ...data, beats: next }, time_ms, c.beats) : c.end_ms + time_ms - c.time_ms
      return [{ old: c, next: { ...c, time_ms, end_ms } }]
    })
  }
  function moveCues() {
    const to = new Map(stale.map((s) => [s.old, s.next]))
    const next = cues.map((c) => to.get(c) ?? c)
    stale = []
    // Two memory points may meet on the same beat.
    change(next.filter((c, i) => c.kind === 'hot' || next.findIndex((x) => same(x, c)) === i))
  }

  // ------------------------------------------------------------------ setting

  /** Where a cue goes now: the line in the middle, on the nearest beat if wanted. */
  function here(): number {
    const ms = Math.round(now() * 1000)
    const i = snap && data ? nearest(data.beats, ms) : -1
    return Math.max(0, i >= 0 ? data!.beats[i][0] : ms)
  }
  function put(c: Cue) {
    change([...cues.filter((x) => !same(x, c)), c])
    chosen = c
  }
  function accept(c: Cue) {
    put(c)
    looping = null
    seek(c.time_ms / 1000)
    // The button is gone: stay in the row, or go on to the cue it became.
    void tick().then(() => document.querySelector<HTMLElement>('.idea, .pad.chosen .hit')?.focus())
  }
  function pad(i: number) {
    const c = hot[i]
    if (c) jump(c)
    else put({ kind: 'hot', slot: i, time_ms: here(), end_ms: null, beats: null, color: COLORS[i], name: '' })
  }
  function memory(loop = false) {
    const ms = here()
    if (points.some((c) => c.time_ms === ms)) return void toast('There is a memory point here already.', { tone: 'info' })
    if (points.length >= 10) return void toast('A song can have 10 memory points.', { tone: 'info' })
    put({ kind: 'memory', slot: null, time_ms: ms, end_ms: loop && data ? loopEnd(data, ms, length) : null, beats: loop ? length : null, color: 'red', name: '' })
  }
  function playFrom(ms: number) {
    looping = null
    seek(ms / 1000)
    resume()
  }
  function jump(c: Cue) {
    chosen = c
    looping = c.end_ms === null ? null : c
    seek(c.time_ms / 1000)
    resume()
  }
  function remove(c: Cue) {
    change(cues.filter((x) => !same(x, c)))
    if (chosen && same(chosen, c)) chosen = null
    if (looping && same(looping, c)) looping = null
  }
  function edit(more: Partial<Cue>) {
    if (!chosen) return
    const old = chosen
    const c = { ...old, ...more }
    if (c.kind === 'memory' && c.time_ms !== old.time_ms && points.some((x) => x.time_ms === c.time_ms)) return
    change([...cues.filter((x) => !same(x, old)), c])
    chosen = c
    if (looping && same(looping, old)) looping = c.end_ms === null ? null : c
  }
  function moveTo(ms: number) {
    if (!chosen || !data) return
    ms = Math.max(0, Math.min(Math.round(data.seconds * 1000), Math.round(ms)))
    edit({ time_ms: ms, end_ms: chosen.end_ms === null ? null : chosen.beats ? loopEnd(data, ms, chosen.beats) : chosen.end_ms + ms - chosen.time_ms })
    seek(ms / 1000)
  }
  function step(by: 1 | -1, fine: boolean) {
    const from = chosen ? chosen.time_ms : Math.round(now() * 1000)
    let to = from + by
    if (!fine && data) {
      const i = nearest(data.beats, from)
      if (i < 0) to = from + by * Math.round(60000 / (data.bpm || 120))
      else {
        // The next beat that way, also from between two.
        const on = Math.abs(data.beats[i][0] - from) <= 2
        const j = on ? i + by : by > 0 ? (data.beats[i][0] > from ? i : i + 1) : data.beats[i][0] < from ? i : i - 1
        to = data.beats[Math.max(0, Math.min(data.beats.length - 1, j))][0]
      }
    }
    if (chosen) moveTo(to)
    else seek(to / 1000)
  }
  function loop(n: number | null) {
    if (!chosen || !data) return
    edit(n === null ? { end_ms: null, beats: null } : { end_ms: loopEnd(data, chosen.time_ms, n), beats: n })
    looping = n === null ? null : chosen
  }

  // A running loop starts again at its end.
  $effect(() => {
    const c = looping
    if (!c || !mine || !player.playing) return
    let raf = 0
    const watch = () => {
      if (now() * 1000 >= c.end_ms!) seek(c.time_ms / 1000)
      raf = requestAnimationFrame(watch)
    }
    watch()
    return () => cancelAnimationFrame(raf)
  })

  function go(by: 1 | -1) {
    const id = list[at + by]
    // Not a new step in the history: "Back" leads to the list, not through every song.
    if (id !== undefined) replaceParams(new URLSearchParams({ of: String(id) }))
  }
  function openSimilar() {
    if (!data) return
    const at = Math.round(now() * 1000)
    const end = Math.round(data.seconds * 1000)
    const found: Stretch[] = []
    if (chosen?.end_ms) found.push({ id: 'loop', name: 'My loop', start_ms: chosen.time_ms, end_ms: chosen.end_ms })
    const p = data.parts.find((x) => at >= x.start_ms && at < x.end_ms)
    if (p) found.push({ id: 'part', name: `This ${PARTS[p.kind].name.toLowerCase()}`, start_ms: p.start_ms, end_ms: Math.min(p.end_ms, end) })
    // Always something: eight bars from the line, or the last ones of the song.
    const long = Math.min(end, Math.round((32 * 60000) / (data.bpm || 120)))
    const from = Math.min(here(), end - long)
    found.push({ id: 'here', name: '8 bars from here', start_ms: from, end_ms: from + long })
    pause()
    looping = null
    similar = found
  }
  /** Another song may have been played in the meantime: this page's song comes back. */
  function mineAgain(ms: number) {
    if (player.track?.id === of || !song) return
    loadSong(song as unknown as Playing)
    seek(ms / 1000)
  }
  function hearMine(ms: number) {
    if (mine && player.playing) return pause()
    mineAgain(ms)
    playFrom(ms)
  }
  function closeSimilar() {
    const ms = similar?.[0].start_ms ?? 0
    similar = null
    pause()
    mineAgain(ms)
  }
  function seekTo(s: number) {
    looping = null
    seek(s)
  }

  function keydown(e: KeyboardEvent) {
    if (e.defaultPrevented || overlayOpen() || typing(e) || e.altKey || !data) return
    if (editing && !/^( |\+|=|-|Arrow(Left|Right))$/.test(e.key)) return // the rest is for the grid
    const undoKey = e.key.toLowerCase() === 'z'
    if ((e.ctrlKey || e.metaKey) && !undoKey) return
    const n = /^(?:Digit|Numpad)([1-8])$/.exec(e.code)
    const onButton = (e.target as HTMLElement).closest('button, a, [role="slider"]')
    if (n) {
      const i = Number(n[1]) - 1
      if (!e.shiftKey) pad(i)
      else if (hot[i]) remove(hot[i])
    } else if (undoKey) undo()
    else if (e.key === ' ' && !onButton) toggle()
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      if ((e.target as HTMLElement).closest('[role="slider"]')) return
      step(e.key === 'ArrowRight' ? 1 : -1, e.shiftKey)
    } else if (e.key.toLowerCase() === 'm') memory()
    else if (e.key.toLowerCase() === 'l') chosen ? loop(chosen.end_ms === null ? length : null) : memory(true)
    else if (e.key.toLowerCase() === 's') snap = !snap
    else if (e.key.toLowerCase() === 'f') openSimilar()
    else if (e.key.toLowerCase() === 'g') openGrid()
    else if (e.key.toLowerCase() === 'n') go(1)
    else if (e.key.toLowerCase() === 'b') go(-1)
    else if (e.key === '+' || e.key === '=') zoom = Math.max(2, zoom / 1.5)
    else if (e.key === '-') zoom = Math.min(64, zoom * 1.5)
    else if (e.key === 'Delete' && chosen) remove(chosen)
    else if (e.key === 'Escape' && chosen) chosen = null
    else return
    e.preventDefault()
  }

  const clock = (ms: number) => `${Math.floor(ms / 60000)}:${((ms % 60000) / 1000).toFixed(3).padStart(6, '0')}`
  const loopName = (n: number) => (n === 0.5 ? '1/2' : String(n))
  const nameOf = (c: Cue) => (c.slot === null ? 'Memory point' : `Hot cue ${LETTERS[c.slot]}`)
  const beat = $derived.by(() => {
    if (!data?.beats.length) return ''
    const i = nearest(data.beats, position * 1000)
    const ones = data.beats.slice(0, i + 1).filter((b) => b[1] === 1).length
    return `bar ${ones || 1}, beat ${data.beats[i][1]}`
  })
</script>

<svelte:window onkeydown={keydown} />

<div class="page cues">
  <header>
    <button class="icon" aria-label="Back" title="Back" onclick={() => history.back()}><ArrowLeft size={18} /></button>
    {#if song}
      <Artwork trackId={song.id} size={64} seed={song.artist} radius="var(--radius)" />
      <div class="who">
        <h1>{song.title ?? song.filename}{#if song.mix}{' '}<span>{song.mix}</span>{/if}</h1>
        <p class="muted">{song.artist ?? 'Unknown artist'}</p>
      </div>
      {#if data?.bpm}<strong class="num">{tempos} BPM</strong>{/if}
      <KeyChip code={song.key_camelot} />
    {:else}<div class="who"><h1>Set cues</h1></div>{/if}
    {#if at >= 0}
      <div class="queue">
        <button class="icon" aria-label="Previous song" title="Previous song (B)" disabled={at === 0} onclick={() => go(-1)}><ChevronLeft size={18} /></button>
        <span class="num">{at + 1} of {list.length}</span>
        <button disabled={at === list.length - 1} title="N" onclick={() => go(1)}>Next song <ChevronRight size={16} /></button>
      </div>
    {/if}
  </header>

  {#if error}
    <Loading {error} onretry={() => open(of)} />
  {:else if !song || !data}
    <Loading rows={5} />
    {#if song}<p class="muted" role="status">Reading the song and finding its beats…</p>{/if}
  {:else}
    {#if !data.sure && !editing}
      <p class="note"><TriangleAlert size={16} /> {data.beats.length ? "Cratewise isn't sure where the beats of this song are, so cues don't snap to them. Turn it on if the lines fit, or set the beat grid yourself." : 'No beats were found in this song. Cues go exactly where you set them.'}</p>
    {/if}
    <BigWave {data} {cues} {chosen} {position} getPosition={now} running={mine && player.playing} bind:seconds={zoom} onseek={seekTo} onshift={editing ? (ms) => editor?.nudge(ms) : undefined} />

    <div class="whole">
      <Waveform trackId={of} duration={data.seconds} {position} getPosition={now} animate={mine && player.playing} onseek={seekTo} height={52} />
      {#each cues as c (`${c.kind}${c.slot}${c.time_ms}`)}
        <i style:left="{(c.time_ms / 10 / data.seconds).toFixed(3)}%" style:background={css(c.color)}></i>
      {/each}
      {#if editing}
        {#each data.sections.slice(1) as s (s[0])}<i class="tempo" style:left="{(s[0] / 10 / data.seconds).toFixed(3)}%"></i>{/each}
      {/if}
      {#if data.parts.length > 1}<PartsStrip parts={data.parts} seconds={data.seconds} {position} onplay={playFrom} />{/if}
    </div>

    <div class="bar">
      <button class="primary play" aria-label={mine && player.playing ? 'Pause' : 'Play'} title="Space" onclick={toggle}><PlayIcon playing={mine && player.playing} size={22} /></button>
      <div class="time"><strong class="num">{clock(position * 1000)}</strong><span class="muted">{beat}</span></div>
      <button class={{ on: snap }} aria-pressed={snap} disabled={!data.beats.length} title="S" onclick={() => (snap = !snap)}><Magnet size={16} /> On the beat</button>
      <div class="zoom" role="group" aria-label="Zoom">
        <span class="muted">Zoom</span>
        <button class="icon" aria-label="Zoom out" title="-" onclick={() => (zoom = Math.min(64, zoom * 1.5))}><Minus size={16} /></button>
        <button class="icon" aria-label="Zoom in" title="+" onclick={() => (zoom = Math.max(2, zoom / 1.5))}><Plus size={16} /></button>
      </div>
      {#if !editing}<button title="Correct the beats (G)" onclick={openGrid}><Grid2x2 size={16} /> Beat grid</button>{/if}
      <button title="Songs with a moment like this one (F)" onclick={openSimilar}><AudioWaveform size={16} /> Similar moments</button>
      <Volume />
      {#if !editing}<button class="ghost undo" disabled={!past.length} onclick={undo}><Undo2 size={16} /> Undo <kbd>Z</kbd></button>{/if}
    </div>
    {#if player.error}<p class="note" role="alert"><TriangleAlert size={16} /> {player.error}</p>{/if}

    {#if editing}
      <GridEditor bind:this={editor} {data} {position} {now} byHand={data.grid === 'hand'} busy={finding} onchange={setGrid} onfound={foundGrid} ondone={closeGrid} />
    {:else}
    {#if stale.length}
      <p class="note stale" role="status">
        {stale.length === 1 ? 'One cue stands' : `${stale.length} cues stand`} on the old beats.
        <button onclick={moveCues}>Move {stale.length === 1 ? 'it' : 'them'} to the new ones</button>
        <button class="ghost" onclick={() => (stale = [])}>Leave {stale.length === 1 ? 'it' : 'them'}</button>
      </p>
    {/if}
    <section aria-label="Hot cues" class="pads">
      {#each hot as c, i (i)}
        <div class={['pad', { set: c, chosen: c && chosen && same(c, chosen) }]} style:--hue={c ? css(c.color) : undefined}>
          <button class="hit" onclick={() => pad(i)} aria-label={c ? `${LETTERS[i]} ${c.name ? `${c.name} ` : ''}${clock(c.time_ms)}, play hot cue` : `${LETTERS[i]} Set hot cue here`} title={String(i + 1)}>
            <b>{LETTERS[i]}</b>
            {#if c}<span class="clip">{c.name || clock(c.time_ms)}</span>{#if c.end_ms !== null}<Repeat size={14} />{/if}{:else}<span class="muted">Set</span>{/if}
          </button>
          {#if c}<button class="off" aria-label="Remove hot cue {LETTERS[i]}" title="Remove (Shift + {i + 1})" onclick={() => remove(c)}><X size={14} /></button>{/if}
        </div>
      {/each}
    </section>

    {#if ideas.length}
      <section aria-label="Suggested cues" class="points">
        <span class="muted">Suggested</span>
        {#each ideas as c (c.time_ms)}
          <button class="idea" style:--hue={css(c.color)} onclick={() => accept(c)}><Plus size={16} /> <i></i><b>{LETTERS[c.slot!]}</b> {c.name} <span class="num muted">{fmt(c.time_ms / 1000)}</span></button>
        {/each}
        {#if ideas.length > 1}<button class="ghost" onclick={() => change([...cues, ...ideas])}>Set all {ideas.length}</button>{/if}
      </section>
    {/if}

    <section aria-label="Memory points" class="points">
      <button onclick={() => memory()}><Plus size={16} /> Memory point <kbd>M</kbd></button>
      <button onclick={() => memory(true)}><Repeat size={16} /> Loop of {loopName(length)} {length > 1 ? 'beats' : 'beat'}{#if !chosen}{' '}<kbd>L</kbd>{/if}</button>
      {#each points as c (c.time_ms)}
        <button class={['point', { chosen: chosen && same(c, chosen) }]} style:--hue={css(c.color)} aria-label="Memory point {c.name} at {clock(c.time_ms)}" onclick={() => jump(c)}>
          <i></i>{c.name || clock(c.time_ms)}{#if c.end_ms !== null}<Repeat size={14} />{/if}
        </button>
      {/each}
    </section>

    {#if cues.length}<p class="muted later">Saved in Cratewise. They go onto the USB stick if “With cues” is ticked there.</p>{/if}

    {#if chosen}
      {@const c = chosen}
      <section class="edit" aria-label={nameOf(c)}>
        <h2>{nameOf(c)} <span class="num muted">{clock(c.time_ms)}</span></h2>
        <div class="row">
          <span class="label">Name</span>
          <input aria-label="Name" maxlength="40" value={c.name} placeholder="No name" onchange={(e) => edit({ name: e.currentTarget.value.trim() })} onkeydown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
          {#each NAMES as n (n)}<button class={['small', { on: c.name === n }]} aria-pressed={c.name === n} onclick={() => edit({ name: c.name === n ? '' : n })}>{n}</button>{/each}
        </div>
        <div class="row">
          <span class="label">Colour</span>
          {#each COLORS as k (k)}<button class={['dot', { on: c.color === k }]} style:--hue={css(k)} aria-label={k} aria-pressed={c.color === k} title={k} onclick={() => edit({ color: k as Color })}></button>{/each}
        </div>
        <div class="row">
          <span class="label">Loop</span>
          <button class={['small', { on: c.end_ms === null }]} aria-pressed={c.end_ms === null} onclick={() => loop(null)}>No loop</button>
          {#each LOOPS as n (n)}<button class={['small num', { on: c.beats === n }]} aria-pressed={c.beats === n} aria-label="{loopName(n)} beats" onclick={() => ((length = n), loop(n))}>{loopName(n)}</button>{/each}
          <span class="muted">beats</span>
          {#if c.end_ms !== null}<button class="small end" onclick={() => (saving = c)}><Download size={16} /> Save loop as WAV…</button>{/if}
        </div>
        <div class="row">
          <span class="label">Move</span>
          <button class="small" title="Left arrow" onclick={() => step(-1, false)}><ChevronLeft size={16} /> A beat</button>
          <button class="small" title="Right arrow" onclick={() => step(1, false)}>A beat <ChevronRight size={16} /></button>
          <button class="small" title="Shift + left arrow" onclick={() => step(-1, true)}>-1 ms</button>
          <button class="small" title="Shift + right arrow" onclick={() => step(1, true)}>+1 ms</button>
          <button class="small ghost end" onclick={() => remove(c)}><X size={16} /> Remove</button>
        </div>
      </section>
    {:else if !cues.length}
      <p class="muted">Play the song or drag the waveform. Press a letter to set a hot cue at the line in the middle; press it again to play from there.</p>
    {/if}
    {/if}
  {/if}
</div>

{#if similar}<Moments trackId={of} choices={similar} onhear={hearMine} onclose={closeSimilar} />{/if}
{#if saving}<SaveLoop trackId={of} loop={saving} onclose={() => (saving = null)} />{/if}

<style>
  .cues {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    overflow: auto;
  }
  .cues > :global(*) {
    flex-shrink: 0;
  }
  header,
  .queue,
  .bar,
  .points,
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-5);
  }
  .who {
    flex: 1;
    min-width: 0;
  }
  h1 {
    margin: 0;
    font-size: var(--t-5);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  h1 span {
    color: var(--muted);
    font-weight: 400;
  }
  p {
    margin: 0;
  }
  .queue {
    gap: var(--s-3);
    margin-left: var(--s-5);
  }
  .note {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    color: var(--warn);
  }
  .stale {
    color: var(--text);
  }
  .whole {
    position: relative;
  }
  .whole > i {
    position: absolute;
    top: -4px;
    height: 56px;
    width: 3px;
    margin-left: -1px;
    border-radius: var(--radius-sm);
    pointer-events: none;
  }
  .whole > .tempo {
    background: var(--cue-pink);
  }
  .play {
    width: 52px;
    height: 52px;
    padding: 0;
    border-radius: 50%;
  }
  .time {
    display: grid;
    width: 9.5rem;
  }
  .time strong {
    font-size: var(--t-4);
  }
  .time span {
    font-size: var(--t-2);
  }
  .on {
    color: var(--text);
    background: var(--accent-soft);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .zoom {
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
  .undo {
    margin-left: auto;
  }
  .pads {
    display: grid;
    grid-template-columns: repeat(8, minmax(0, 1fr));
    gap: var(--s-4);
  }
  .pad {
    position: relative;
  }
  .hit {
    display: grid;
    align-content: center;
    justify-content: start;
    justify-items: start;
    gap: var(--s-1);
    width: 100%;
    height: 84px;
    padding: var(--s-4) var(--s-5);
    text-align: left;
    background: var(--surface-2);
  }
  .hit b {
    font-size: var(--t-5);
    line-height: 1;
  }
  .hit span {
    max-width: 100%;
    font-size: var(--t-2);
  }
  .set .hit {
    color: var(--on-cue);
    background: var(--hue);
  }
  .hit :global(svg) {
    position: absolute;
    right: var(--s-5);
    bottom: var(--s-4);
  }
  .pad.chosen .hit,
  .point.chosen {
    outline: 3px solid var(--text);
    outline-offset: 2px;
  }
  .off {
    position: absolute;
    top: var(--s-2);
    right: var(--s-2);
    display: grid;
    place-items: center;
    width: 28px;
    min-height: 28px;
    height: 28px;
    padding: 0;
    color: var(--on-cue);
    background: none;
    border: 0;
  }
  .points,
  .row {
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .idea {
    border-style: dashed;
  }
  .idea i,
  .point i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--hue);
  }
  .edit {
    display: grid;
    gap: var(--s-4);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  h2 span {
    margin-left: var(--s-3);
    font-size: var(--t-3);
    font-weight: 400;
  }
  .later {
    font-size: var(--t-2);
  }
  .label {
    width: 4.5rem;
    color: var(--muted);
  }
  .row input {
    width: 12rem;
  }
  .dot {
    width: var(--control);
    height: var(--control);
    padding: 0;
    border-radius: 50%;
    background: var(--hue);
    background-clip: content-box;
    border: 5px solid transparent;
  }
  .dot.on {
    box-shadow: 0 0 0 2px var(--text);
  }
  .end {
    margin-left: auto;
  }
</style>
