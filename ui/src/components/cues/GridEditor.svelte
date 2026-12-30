<script lang="ts">
  // Correct the beat grid (M39): two moments are enough. Near the start "the one is here", near the end "a beat is here
  // too", and the tempo follows. The rest is for songs that need more. The page has the waveform and the player.
  import { Check, Metronome, Minus, Plus, Undo2, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { clicking } from '../../lib/click'
  import type { Beats } from '../../lib/cues.svelte'
  import { FAR, join, MAX_BPM, MIN_BPM, oneAt, recount, sectionAt, shift, split, tapped, tempo, tempoFrom, type Section } from '../../lib/grid'
  import { seek } from '../../lib/player.svelte'
  import { toast } from '../../lib/toast.svelte'
  import { overlayOpen, typing } from '../../lib/ui.svelte'

  let { data, position, now, kept, busy, onchange, onfound, ondone }: {
    data: Beats
    position: number
    /** Where the song is, in seconds, to the millisecond. */
    now: () => number
    /** Set by the user or imported, so there is a way back. */
    kept: boolean
    /** The found grid is on its way. */
    busy: boolean
    onchange: (next: Section[]) => void
    onfound: () => void
    ondone: () => void
  } = $props()

  let past = $state.raw<Section[][]>([])
  /** The beat that stays where it is when the tempo changes, in ms: the last one that was set. */
  let anchor = $state<number | null>(null)
  let taps = $state.raw<number[]>([])
  let click = $state(false)
  const list = $derived(data.sections)
  const i = $derived(sectionAt(list, position * 1000))
  const many = $derived(list.length > 1)
  const fixed = $derived.by(() => {
    const end = list[i + 1]?.[0] ?? Infinity
    if (anchor !== null && anchor >= (i ? list[i][0] - 1 : 0) && anchor < end) return anchor
    return list[i]?.[0] ?? 0
  })

  function change(next: Section[] | null, undoable = true): boolean {
    if (!next) {
      toast('That would put two changes of tempo on top of each other.', { tone: 'info' })
      return false
    }
    if (undoable) past = [...past, list]
    onchange(next)
    return true
  }
  function undo() {
    const before = past.at(-1)
    if (!before) return
    past = past.slice(0, -1)
    anchor = null
    onchange(before)
  }
  const line = () => Math.round(now() * 1000)
  function one() {
    const ms = line()
    if (change(oneAt(list, i, ms))) anchor = ms
  }
  function too() {
    const bpm = tempoFrom(list, i, fixed, line())
    if (bpm === null) return void toast(`Go further away first: at least ${FAR} beats from the one you set.`, { tone: 'info' })
    setTempo(bpm)
  }
  function setTempo(bpm: number, undoable = true) {
    if (!(bpm >= MIN_BPM && bpm <= MAX_BPM)) return void toast(`The tempo has to be between ${MIN_BPM} and ${MAX_BPM} BPM.`, { tone: 'info' })
    change(tempo(list, i, fixed, bpm), undoable)
  }
  export function nudge(ms: number) {
    if (change(shift(list, i, ms)) && anchor !== null) anchor += ms
  }
  function tap() {
    const ms = line()
    if (taps.length && (ms - taps[taps.length - 1] > 3000 || ms <= taps[taps.length - 1])) taps = []
    taps = [...taps, ms]
    const bpm = tapped(taps)
    if (bpm) setTempo(bpm, taps.length === 4) // one step to undo, however long one taps
  }
  function begin() {
    // The beat nearest to the end could lie behind it.
    const made = split(list, Math.min(line(), data.seconds * 1000 - 60000 / data.bpm))
    if (!made) return void toast('A tempo of its own starts here already.', { tone: 'info' })
    if (change(made.list)) {
      anchor = made.at
      seek(made.at / 1000)
    }
  }
  $effect(() => {
    if (click) return clicking(() => data.beats)
  })
  onMount(() => document.querySelector<HTMLElement>('.one')?.focus())

  function keydown(e: KeyboardEvent) {
    if (e.defaultPrevented || overlayOpen() || typing(e) || e.altKey) return
    const k = e.key.toLowerCase()
    if ((e.ctrlKey || e.metaKey) && k !== 'z') return
    if (k === 'z') undo()
    else if (k === 'o') one()
    else if (k === 'f') too()
    else if (k === 't') tap()
    else if (k === 'c') click = !click
    else if (k === 'n') begin()
    else if (e.code === 'Comma') nudge(e.shiftKey ? -10 : -1)
    else if (e.code === 'Period') nudge(e.shiftKey ? 10 : 1)
    else if (k === 'escape' || k === 'g') ondone()
    else return
    e.preventDefault()
  }
  const clock = (ms: number) => `${Math.floor(ms / 60000)}:${((ms % 60000) / 1000).toFixed(3).padStart(6, '0')}`
  const show = (bpm: number) => String(Math.round(bpm * 1000) / 1000)
  /** The first and the last beat of this tempo that one hears well: where the low end is strong. */
  const clear = $derived.by(() => {
    const [from, to] = [i ? list[i][0] : 0, list[i + 1]?.[0] ?? data.seconds * 1000]
    const those = data.beats.filter((b) => b[0] >= from && b[0] < to - 1)
    const low = data.wave.low
    const loud = (ms: number) => { const at = Math.round((ms / 1000) * data.per_second); let m = 0; for (let k = at - 6; k <= at + 12; k++) m = Math.max(m, low[k] ?? 0); return m }
    const all = those.map((b) => loud(b[0]))
    const enough = Math.max(1, ...all) * 0.6
    const [a, z] = [all.findIndex((v) => v >= enough), all.findLastIndex((v) => v >= enough)]
    // The first "1" from there.
    const one = those.slice(Math.max(0, a), Math.max(0, a) + 4).find((b) => b[1] === 1) ?? those[Math.max(0, a)]
    return { first: one?.[0] ?? from, last: those[z]?.[0] ?? from }
  })
</script>

<svelte:window onkeydown={keydown} />

<section class="grid" aria-label="Beat grid">
  <header>
    <h2>Beat grid</h2>
    <span class="badge" role="status">{busy ? 'Finding the beats…' : data.grid === 'hand' ? 'Set by you' : data.grid === 'rekordbox' ? 'From Rekordbox' : list.length ? 'Found by Cratewise' : 'No beats found'}</span>
    {#if many}<span class="muted">Tempo {i + 1} of {list.length}</span>{/if}
    <button class={['end', { on: click }]} aria-pressed={click} onclick={() => (click = !click)}><Metronome size={16} /> Click <kbd>C</kbd></button>
    <button class="ghost" disabled={!past.length} onclick={undo}><Undo2 size={16} /> Undo <kbd>Z</kbd></button>
    {#if kept}<button class="ghost" disabled={busy} onclick={() => { past = [...past, list]; anchor = null; onfound() }}>Back to the automatic grid</button>{/if}
    <button class="primary" onclick={ondone}><Check size={16} /> Done</button>
  </header>

  <ol>
    <li>
      <button class="link" onclick={() => seek(clear.first / 1000)}>Go to the start</button>
      <button class="one" title="What is at the line is the first beat of a bar" onclick={one}>Set the “1” here <kbd>O</kbd></button>
    </li>
    <li>
      <button class="link" onclick={() => seek(clear.last / 1000)}>Go to the end</button>
      <button title="Put the line on a beat: the tempo changes so that the grid meets it. What you set before stays." onclick={too}>Fit the tempo to this beat <kbd>F</kbd></button>
    </li>
    <li class="muted">The lines fit at both ends? Then they fit in between.</li>
  </ol>

  <div class="row">
    <span class="label">Tempo</span>
    <input class="num" type="text" inputmode="decimal" aria-label="Tempo in BPM" value={list[i] ? show(list[i][1]) : ''} onchange={(e) => { setTempo(Number(e.currentTarget.value.replace(',', '.'))); e.currentTarget.value = show(list[i][1]) }} onkeydown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
    <span class="muted">BPM</span>
    <button class="icon" aria-label="0.01 BPM slower" title="0.01 slower" onclick={() => setTempo(list[i][1] - 0.01)}><Minus size={16} /></button>
    <button class="icon" aria-label="0.01 BPM faster" title="0.01 faster" onclick={() => setTempo(list[i][1] + 0.01)}><Plus size={16} /></button>
    <button onclick={() => setTempo(list[i][1] / 2)}>Half</button>
    <button onclick={() => setTempo(list[i][1] * 2)}>Double</button>
    <button title="On every beat, at least four times, while the song plays" onclick={tap}>Tap <kbd>T</kbd></button>
  </div>
  <div class="row">
    <span class="label">Move</span>
    <button onclick={() => nudge(-10)} title="Shift + ,">−10 ms</button>
    <button onclick={() => nudge(-1)} title=",">−1 ms</button>
    <button onclick={() => nudge(1)} title=".">+1 ms</button>
    <button onclick={() => nudge(10)} title="Shift + .">+10 ms</button>
    <span class="muted">or drag the waveform with Shift</span>
    <span class="label count">The “1”</span>
    <button onclick={() => change(recount(list, i, 1))}>A beat earlier</button>
    <button onclick={() => change(recount(list, i, -1))}>A beat later</button>
  </div>
  <div class="row">
    <span class="label">Changes</span>
    <button title="For a song that changes its tempo" onclick={begin}><Plus size={16} /> New tempo from here <kbd>N</kbd></button>
    {#if many}
      {#each list as s, k (k)}
        <span class={['part', { here: k === i }]}>
          <button class="ghost" aria-current={k === i} onclick={() => seek((k ? s[0] : Math.max(0, s[0])) / 1000)}><span class="num muted">{clock(k ? s[0] : 0).slice(0, -4)}</span> <strong class="num">{show(s[1])}</strong></button>
          {#if k}<button class="ghost icon" aria-label="Remove the change at {clock(s[0])}" title="Remove: the tempo before goes on" onclick={() => change(join(list, k))}><X size={14} /></button>{/if}
        </span>
      {/each}
    {/if}
  </div>
</section>

<style>
  .grid {
    display: grid;
    gap: var(--s-5);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  header,
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  .end {
    margin-left: auto;
  }
  .on {
    background: var(--accent-soft);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  ol {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4) var(--s-7);
    margin: 0;
    padding: 0;
    list-style: none;
    counter-reset: step;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    counter-increment: step;
  }
  li:not(.muted)::before {
    content: counter(step) '.';
    font-weight: 600;
  }
  .label {
    width: 4.5rem;
    color: var(--muted);
  }
  .count {
    width: auto;
    margin-left: var(--s-6);
  }
  .row input {
    width: 7rem;
  }
  .part {
    display: flex;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius);
  }
  .here {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
</style>
