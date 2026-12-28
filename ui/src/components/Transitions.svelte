<script lang="ts">
  // Hear how one song goes over into the next, one pair after the other (M37). For listening
  // only: nothing is saved, no file is changed.
  import { onMount, untrack } from 'svelte'
  import { ChevronLeft, ChevronRight, SkipBack, SkipForward } from '@lucide/svelte'
  import { errorText, type MatchedFile } from '../lib/api'
  import * as f from '../lib/format'
  import { keysMix } from '../lib/keys'
  import { course, getReady, loadMix, mixer, peaks, playMix, position, stopMix, type Mix, type MixSide } from '../lib/mix.svelte'
  import { player } from '../lib/player.svelte'
  import Dialog from './Dialog.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayIcon from './PlayIcon.svelte'

  let { songs, start = 0, onclose }: { songs: MatchedFile[]; start?: number; onclose: () => void } = $props()

  const LENGTHS = [
    { bars: 0, name: 'Cut' },
    { bars: 8, name: '8 bars' },
    { bars: 16, name: '16 bars' },
    { bars: 32, name: '32 bars' },
  ]
  const STEP = 8

  let i = $state(untrack(() => Math.min(start, songs.length - 2)))
  let bars = $state(16)
  let shift = $state([0, 0])
  let mix = $state.raw<Mix | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(true)
  const pair = $derived([songs[i], songs[i + 1]])

  let asked: AbortController | undefined
  async function load(play: boolean) {
    asked?.abort()
    const mine = (asked = new AbortController())
    stopMix()
    busy = true
    error = null
    try {
      const got = await fetchMix(mine.signal)
      if (mine.signal.aborted) return
      mix = got
      shift = [got.plan.a.shift, got.plan.b.shift]
      mixer.at = 0
      if (play) void playMix(got)
      prepareNext()
    } catch (e) {
      if (mine.signal.aborted) return
      mix = null
      error = errorText(e)
    }
    busy = false
  }
  // The next pair is loaded while this one plays, so it starts at once.
  let coming: { key: string; mix: Promise<Mix>; stop: AbortController } | undefined
  const keyOf = (at: number) => `${songs[at].id}-${songs[at + 1].id}-${bars}`
  function fetchMix(signal: AbortSignal): Promise<Mix> {
    const now = () => loadMix(pair[0].id, pair[1].id, { bars, shift_a: shift[0], shift_b: shift[1] }, signal)
    const ready = coming?.key === keyOf(i) && !shift[0] && !shift[1] ? coming : undefined
    if (!ready) coming?.stop.abort()
    coming = undefined
    return ready ? ready.mix.catch(now) : now()
  }
  function prepareNext() {
    if (i + 2 >= songs.length) return
    const stop = new AbortController()
    const mix = loadMix(songs[i + 1].id, songs[i + 2].id, { bars, shift_a: 0, shift_b: 0 }, stop.signal)
    mix.catch(() => {}) // said when it is that pair's turn
    coming = { key: keyOf(i + 1), mix, stop }
  }
  function go(to: number) {
    if (to < 0 || to > songs.length - 2) return
    i = to
    shift = [0, 0]
    mix = null
    void load(true)
  }
  function toggle() {
    if (mixer.playing) stopMix()
    else if (mix) void playMix(mix, mixer.at)
  }
  // The player at the bottom and this one never sound together.
  $effect(() => {
    if (player.playing) untrack(stopMix)
  })
  onMount(() => {
    void load(true)
    getReady([...songs.slice(i), ...songs.slice(0, i)])
    return () => {
      asked?.abort()
      coming?.stop.abort()
      stopMix()
      mixer.at = 0
    }
  })
  function keydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const t = e.target as HTMLElement
    if (e.key === ' ' && !t.closest('button, input')) toggle()
    else if ((e.key === 'n' || e.key === 'p') && !t.closest('input')) go(i + (e.key === 'n' ? 1 : -1))
    else return
    e.preventDefault()
    e.stopImmediatePropagation()
  }

  // The picture: both songs on one time line, each as loud as it is heard.
  const W = 640
  const H = 56
  const pictures = $derived.by(() => {
    if (!mix) return []
    const { plan, seconds } = mix
    const ways = course(plan)
    return ([[mix.a, 0, ways.a.volume], [mix.b, plan.lead_s, ways.b.volume]] as const).map(([buffer, from, volume]) => {
      const n = Math.max(1, Math.round((buffer.duration / seconds) * W) >> 1)
      const x0 = (from / seconds) * W
      const loud = peaks(buffer, n)
      let d = ''
      for (let k = 0; k < n; k++) {
        const h = Math.max(1, loud[k] * (H - 4))
        d += `M${(x0 + k * 2).toFixed(1)} ${((H - h) / 2).toFixed(1)}v${h.toFixed(1)}`
      }
      const line = [...volume, [seconds, volume.at(-1)![1]] as const].map(([t, v]) => `${((t / seconds) * W).toFixed(1)},${(H - 2 - v * (H - 4)).toFixed(1)}`)
      return { d, line: line.join(' ') }
    })
  })
  let now = $state(0)
  $effect(() => {
    now = mixer.at
    if (!mixer.playing) return
    let raf = 0
    const tick = () => ((now = position()), (raf = requestAnimationFrame(tick)))
    tick()
    return () => cancelAnimationFrame(raf)
  })
  function jump(to: number) {
    if (!mix) return
    const t = Math.max(0, Math.min(to, mix.seconds - 0.1))
    if (mixer.playing) void playMix(mix, t)
    else mixer.at = t
  }
  function point(e: MouseEvent) {
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect()
    jump(((e.clientX - box.left) / box.width) * (mix?.seconds ?? 0))
  }
  function slide(e: KeyboardEvent) {
    const by = { ArrowLeft: -2, ArrowRight: 2, Home: -1e6, End: 1e6 }[e.key]
    if (by === undefined) return
    e.preventDefault()
    jump(now + by)
  }

  const facts = $derived.by(() => {
    if (!mix) return ''
    const { plan } = mix
    const [a, b] = pair
    const out: string[] = []
    if (plan.why === 'tempo') out.push('Too far apart in tempo to play together, so this is a straight cut')
    else if (plan.why === 'grid') out.push("The beats of these songs aren't clear enough to play them together, so this is a straight cut")
    else {
      if (plan.bars && plan.bars < bars) out.push(`Only ${plan.bars} bars fit`)
      const change = (plan.b.tempo - 1) * 100
      if (Math.abs(change) >= 0.05) out.push(`The second song runs ${Math.abs(change).toFixed(1)} % ${change > 0 ? 'faster' : 'slower'} to match`)
    }
    if (a.key_camelot && b.key_camelot) out.push(a.key_camelot === b.key_camelot ? 'same key' : keysMix(a.key_camelot, b.key_camelot) ? 'the keys mix' : 'the keys clash')
    const text = out.join('; ')
    return text && `${text[0].toUpperCase()}${text.slice(1)}.`
  })
  const where = (s: MixSide, name: string) => `${f.duration(s.at_s)}${s.shift ? '' : s.by === 'cue' ? `, your cue “${name}”` : s.by === 'part' ? `, by its ${name.toLowerCase()}` : ''}`
</script>

<svelte:window onkeydowncapture={keydown} />

<Dialog title="Hear the transitions" width="46rem" {onclose}>
  <p class="count muted num" role="status">Transition {i + 1} of {songs.length - 1}</p>
  <div class={['pair', { stale: busy }]} aria-busy={busy}>
    {#each pair as t, n (n)}
      {@const s = mix && (n ? mix.plan.b : mix.plan.a)}
      <div class="song">
        <span class="what"><span class="clip"><b>{t.title}</b>{#if t.mix}{' '}<span class="muted">{t.mix}</span>{/if}</span><span class="clip muted small">{t.artist}</span></span>
        <span class="num">{t.bpm ? f.bpm(t.bpm) : ''}</span>
        <span class="key">{#if t.key_camelot}<KeyChip code={t.key_camelot} size="sm" />{/if}</span>
        <span class="move">
          <span class="muted small num">{s ? `${n ? 'Comes in at' : 'Goes out from'} ${where(s, n ? 'Intro' : 'Outro')}` : ''}</span>
          <button class="icon small" title="8 bars earlier" aria-label="{t.title}: 8 bars earlier" disabled={busy || !s || s.shift <= s.low} onclick={() => ((shift[n] -= STEP), load(true))}><ChevronLeft size={16} /></button>
          <button class="icon small" title="8 bars later" aria-label="{t.title}: 8 bars later" disabled={busy || !s || s.shift >= s.high} onclick={() => ((shift[n] += STEP), load(true))}><ChevronRight size={16} /></button>
        </span>
      </div>
      {#if n === 0}
        <!-- svelte-ignore a11y_click_events_have_key_events (the arrow keys move it) -->
        <div class="picture" role="slider" tabindex="0" aria-label="Position in the transition" aria-valuemin="0" aria-valuemax={Math.round(mix?.seconds ?? 0)} aria-valuenow={Math.round(now)} aria-valuetext={f.duration(now)} onclick={point} onkeydown={slide}>
          {#if mix}
            {@const { plan, seconds } = mix}
            {#if plan.blend_s}<span class="both" style:left="{(plan.lead_s / seconds) * 100}%" style:width="{(plan.blend_s / seconds) * 100}%"></span>{/if}
            {#each pictures as p, k (k)}
              <svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" class={k ? 'second' : 'first'} aria-hidden="true"><path d={p.d} /><polyline points={p.line} /></svg>
            {/each}
            <span class="now" style:left="{(now / seconds) * 100}%"></span>
          {:else if error}<p class="error" role="alert">{error}</p>
          {:else}<p class="muted">Listening for the beats. The first time this takes a few seconds…</p>{/if}
        </div>
      {/if}
    {/each}
  </div>
  <p class="facts muted">{facts}</p>
  <div class="bar">
    <button class="icon" title="Transition before (P)" aria-label="Transition before" disabled={i === 0} onclick={() => go(i - 1)}><SkipBack size={18} /></button>
    <button class="primary big" data-autofocus disabled={!mix} onclick={toggle}><PlayIcon playing={mixer.playing} size={16} /> {mixer.playing ? 'Pause' : 'Play'}</button>
    <button class="icon" title="Next transition (N)" aria-label="Next transition" disabled={i >= songs.length - 2} onclick={() => go(i + 1)}><SkipForward size={18} /></button>
    <span class="muted num small">{f.duration(now)} / {f.duration(mix?.seconds ?? 0)}</span>
    <span class="seg" role="group" aria-label="Both play together for">
      {#each LENGTHS as l (l.bars)}<button aria-pressed={bars === l.bars} onclick={() => ((bars = l.bars), load(true))}>{l.name}</button>{/each}
    </span>
  </div>
  {#snippet buttons()}
    <span class="muted note small">Only for listening. Your files and the playlist stay as they are.</span>
    <button onclick={onclose}>Close</button>
  {/snippet}
</Dialog>

<style>
  .count,
  .facts {
    margin: 0;
  }
  .facts {
    min-height: 3em;
    margin-top: var(--s-4);
  }
  .pair {
    display: grid;
    gap: var(--s-4);
    margin-top: var(--s-4);
  }
  .stale .picture {
    opacity: 0.6;
  }
  .song {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .what {
    flex: 1;
    display: grid;
    min-width: 0;
  }
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .small {
    font-size: var(--t-2);
  }
  .key {
    width: 2.6rem;
  }
  .move {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--s-2);
    min-width: 17rem;
  }
  .picture {
    position: relative;
    display: grid;
    height: 128px;
    border-radius: var(--radius);
    background: var(--surface-2);
    overflow: hidden;
    cursor: pointer;
  }
  .picture p {
    place-self: center;
    margin: 0;
  }
  svg {
    width: 100%;
    height: 64px;
  }
  path {
    stroke-width: 1.4;
  }
  .first path {
    stroke: var(--wave-low);
  }
  .second path {
    stroke: var(--wave-mid);
  }
  polyline {
    fill: none;
    stroke: var(--text);
    stroke-width: 1.5;
    vector-effect: non-scaling-stroke;
  }
  .both {
    position: absolute;
    inset: 0 auto;
    background: var(--accent-row);
  }
  svg,
  .now {
    z-index: 1;
  }
  .now {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    background: var(--text);
  }
  .bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
  }
  .seg {
    margin-left: auto;
  }
  .note {
    margin-right: auto;
    align-self: center;
  }
</style>
