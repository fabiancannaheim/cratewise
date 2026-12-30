<script lang="ts">
  // A round as a field (D-120): the genres are circles that overlap, and where the song is put down is the answer.
  // Well inside: it lives there. Near the rim: only just. Where two circles meet: between the two, nearer to the one or the
  // other (D-127). A second genre that lies further away moves next to the first. In "Odd one out" the songs lie in
  // one circle and the odd one is pulled out of it. Everything also works by clicking a circle or a song, and by keys.
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { familySlots, genreState, seriesColor, slotOf } from '../../lib/genres.svelte'
  import { overlayOpen, typing } from '../../lib/ui.svelte'
  import { between, titleOf, type RoundProps, type Song } from '../../lib/games'
  import Artwork from '../Artwork.svelte'
  import PlayCover from '../PlayCover.svelte'
  import Waveform from '../Waveform.svelte'

  let { game, round, picked, borderline, share, onpick, hear }: RoundProps = $props()
  const FOOT = 140 // a genre's name, cover and title
  const COVER = $derived(game.kind === 'odd' ? 104 : 76)
  const RIM = 0.72 // nearer to the rim than this: only just
  const WIDE = 0.7 // a circle's radius by the distance of two: how wide the place between them is
  const LEAST = 0.1 // less than this of a second genre is none
  let width = $state(0)
  const gap = $derived(Math.min(width / (round.homes.length + 2 * WIDE - 1), 275))
  // Room for the song above the circles, and for what stands in them where they are small.
  const H = $derived(game.kind === 'odd' ? 500 : COVER + 48 + gap * WIDE + Math.max(gap * WIDE, 0.2 * gap * WIDE + FOOT))
  const odd = $derived(game.kind === 'odd')
  const here = (s: Song) => player.track?.id === s.id
  const colours = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const colour = (id: number | null) => (id === null || !genreState.byId.has(id) ? 'var(--series-other)' : seriesColor(slotOf(id, colours, genreState.byId)))

  type Point = { x: number; y: number }
  type Ring = Point & { id: number; name: string; r: number; song: Song | null }
  // The order the circles lie in. Two chosen genres have to be neighbours to have something between them.
  // svelte-ignore state_referenced_locally (a round is a new field)
  let seats = $state(round.homes.map((h) => h.id))
  const rings = $derived.by((): Ring[] => {
    if (odd) return [{ id: game.genre_id ?? 0, name: game.name, x: width / 2, y: H / 2, r: H / 2 - 4, song: null }]
    const n = round.homes.length
    const r = gap * WIDE
    return round.homes.map((h) => ({ ...h, x: width / 2 + (seats.indexOf(h.id) - (n - 1) / 2) * gap, y: COVER + 44 + r, r }))
  })
  $effect(() => {
    if (odd || picked.length !== 2) return
    const [a, b] = picked.map((id) => seats.indexOf(id))
    if (Math.abs(a - b) === 1) return
    const rest = seats.filter((id) => id !== picked[1])
    rest.splice(rest.indexOf(picked[0]) + (b > a ? 1 : 0), 0, picked[1])
    seats = rest
  })
  /** The two chosen circles from left to right, and how much of the song is the left one. */
  const pair = $derived.by(() => {
    if (odd || picked.length !== 2) return null
    const [a, b] = rings.filter((g) => picked.includes(g.id)).sort((p, q) => p.x - q.x)
    return { a, b, left: a.id === picked[0] ? share : 1 - share }
  })
  const hues = $derived.by(() => {
    if (!pair) return null
    const [a, b] = [colour(pair.a.id), colour(pair.b.id)]
    // Two genres of one family have one colour: a paler one for the right, or nothing would blend.
    return { a, b: a === b ? `color-mix(in oklab, ${b}, var(--text) 55%)` : b }
  })
  function lens({ a, b }: { a: Ring; b: Ring }): string {
    const x = (a.x + b.x) / 2
    const h = Math.sqrt(Math.max(0, a.r ** 2 - ((b.x - a.x) / 2) ** 2))
    return `M${x} ${a.y - h}A${a.r} ${a.r} 0 0 1 ${x} ${a.y + h}A${a.r} ${a.r} 0 0 1 ${x} ${a.y - h}Z`
  }
  /** Say how much is the left one: by the slider and the arrow keys. */
  function lean(left: number) {
    if (!pair) return
    dropped = null
    onpick([pair.a.id, pair.b.id], false, middle(Math.min(1 - LEAST, Math.max(LEAST, left))))
  }
  const middle = (part: number) => (Math.abs(part - 0.5) < 0.05 ? 0.5 : Math.round(part * 100) / 100)
  function keydown(e: KeyboardEvent) {
    const by = { ArrowLeft: 1, ArrowRight: -1 }[e.key]
    if (!by || !pair || overlayOpen() || typing(e) || e.altKey || e.ctrlKey || e.metaKey || (e.target as HTMLElement).closest?.('[role="slider"]')) return
    e.preventDefault()
    e.stopPropagation() // the player bar listens for the same keys
    lean(pair.left + by * 0.1)
  }
  // A dot for so many songs of the genre: how big it is can be seen. Always in the same places.
  function dots(g: Ring): Point[] {
    const n = Math.min(90, Math.ceil((genreState.byId.get(g.id)?.tracks ?? 0) / 5))
    return Array.from({ length: n }, (_, i) => {
      const a = i * 2.39996 + g.id
      const d = g.r * 0.94 * Math.sqrt((i + 0.5) / n)
      return { x: d * Math.cos(a), y: d * Math.sin(a) }
    })
  }
  const rest = (i: number): Point =>
    odd ? { x: width / 2 + (i - 1) * 156, y: i === 1 ? 128 : 236 } : { x: width / 2, y: COVER / 2 + 4 }

  // Where a song lies: where it was dropped, else where the answer (by click or key) puts it.
  let dropped = $state<{ id: number; at: Point } | null>(null)
  let drag = $state<{ id: number; from: Point; start: Point; moved: boolean } | null>(null)
  function placed(s: Song, i: number): Point {
    if (dropped?.id === s.id) return dropped.at
    if (odd) return picked.includes(s.id) ? { x: width / 2 + (i === 0 ? -1 : 1) * (H / 2 + 100), y: H / 2 - 40 } : rest(i)
    const on = rings.filter((g) => picked.includes(g.id))
    if (!on.length) return rest(i)
    if (pair) return { x: pair.a.x + (pair.b.x - pair.a.x) * (WIDE - pair.left * (2 * WIDE - 1)), y: pair.a.y - pair.a.r * 0.05 }
    return { x: on[0].x, y: on[0].y - on[0].r * (borderline ? 0.86 : 0.4) }
  }
  const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)

  function down(e: PointerEvent, s: Song, i: number) {
    if (e.button) return
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    drag = { id: s.id, from: placed(s, i), start: { x: e.clientX, y: e.clientY }, moved: false }
  }
  function move(e: PointerEvent) {
    if (!drag) return
    const dx = e.clientX - drag.start.x
    const dy = e.clientY - drag.start.y
    if (!drag.moved && Math.hypot(dx, dy) < 6) return
    drag.moved = true
    const at = { x: Math.min(width - 20, Math.max(20, drag.from.x + dx)), y: Math.min(H - 20, Math.max(20, drag.from.y + dy)) }
    dropped = { id: drag.id, at }
    read(at, drag.id)
  }
  /** The answer that a place stands for. */
  function read(at: Point, song: number) {
    if (odd) return onpick(distance(at, rings[0]) > rings[0].r ? [song] : picked.filter((p) => p !== song), false)
    const inside = rings.filter((g) => distance(at, g) < g.r).sort((a, b) => distance(at, a) / a.r - distance(at, b) / b.r).slice(0, 2)
    // How deep it lies in each of the two circles: on the rim of one it is all the other.
    const [p = 0, q = 0] = inside.map((g) => 1 - distance(at, g) / g.r)
    const part = q ? p / (p + q) : 1
    if (part > 1 - LEAST) inside.length = Math.min(inside.length, 1)
    onpick(inside.map((g) => g.id), !q && !!p && p < 1 - RIM, middle(part))
  }
  function up(s: Song) {
    const was = drag
    drag = null
    if (!was) return
    if (!was.moved) hear(s)
    else if (!picked.length) dropped = null // outside of everything: back to where it was
  }
  function choose(id: number) {
    dropped = null
    if (picked.includes(id)) onpick(picked.filter((p) => p !== id), borderline)
    else onpick(odd ? [id] : [...picked, id].slice(-2), borderline)
  }
  // Answered by key or button, the song goes there by itself.
  $effect(() => {
    if (!picked.length && !drag) dropped = null
  })
  const verdict = $derived(pair ? between(pair.a.name, pair.b.name, pair.left) : (rings.find((g) => g.id === picked[0])?.name ?? ''))
  const all = $derived([...round.songs, ...round.homes.map((h) => h.song)])
  const sounding = $derived(all.find(here) ?? round.songs[0])
</script>

<svelte:window onkeydowncapture={keydown} />

<div class="field" bind:clientWidth={width} style:height="{H}px" style:--cover="{COVER}px">
  {#if width}
  <svg viewBox="0 0 {width} {H}" aria-hidden="true">
    {#each rings as g (g.id)}
      {@const on = !odd && picked.includes(g.id)}
      <g style:--c={colour(g.id)} style:--part={pair && on ? (g.id === pair.a.id ? pair.left : 1 - pair.left) : 1} class={['ring', { on }]} style:transform="translate({g.x}px, {g.y}px)">
        <circle class="halo" r={g.r} />
        {#if !odd}
          <circle class="core" r={g.r * RIM} />
          <text y={-g.r * 0.8}>only just</text>
          <text y={-g.r * 0.52}>yes</text>
        {/if}
        {#each dots(g) as d, i (i)}<circle class="dot" cx={d.x} cy={d.y} r="1.8" />{/each}
      </g>
    {/each}
    {#if pair}
      {#key `${pair.a.id} ${pair.b.id}`}
        <g class="lens" style:--a={hues?.a} style:--b={hues?.b}>
          <linearGradient id="between"><stop offset="0" class="a" /><stop offset="1" class="b" /></linearGradient>
          <path d={lens(pair)} fill="url(#between)" />
        </g>
      {/key}
    {/if}
  </svg>
  {#if odd}
    <span class="genre" style:left="{rings[0].x}px" style:top="{H - 60}px">{game.name}</span>
  {:else}
    {#each rings as g, i (g.id)}
      <div class="home" style:transform="translate({g.x}px, {g.y + g.r * 0.2}px) translateX(-50%)" style:width="{g.r * 1.3}px">
        <button class={['name', { on: picked.includes(g.id) }]} aria-pressed={picked.includes(g.id)} onclick={() => choose(g.id)}>{g.name} <kbd>⇧{i + 1}</kbd></button>
        {#if g.song}
          <PlayCover trackId={g.song.id} seed={g.song.artist} size={72} name="{g.song.title}, which stands for {g.name}" on={here(g.song) && player.playing} onclick={() => hear(g.song!)} />
          <span class="title" title="{titleOf(g.song)}, {g.song.artist ?? 'Unknown artist'}">{titleOf(g.song)}</span>
        {/if}
      </div>
    {/each}
  {/if}
  {#each round.songs as s, i (s.id)}
    {@const at = placed(s, i)}
    <button
      class={['record', { held: drag?.id === s.id && drag.moved, out: odd && picked.includes(s.id), sounding: here(s) && player.playing, between: !!pair }]}
      style:--a={hues?.a} style:--b={hues?.b} style:--left={pair && `${100 * pair.left}%`}
      style:transform="translate({at.x - COVER / 2}px, {at.y - COVER / 2}px)"
      aria-label={odd ? `${i + 1}, ${titleOf(s)}: ${picked.includes(s.id) ? 'doesn’t belong' : 'belongs'}. Listen` : `Listen to ${titleOf(s)}`}
      title="{s.artist ?? 'Unknown artist'} – {titleOf(s)}"
      onpointerdown={(e) => down(e, s, i)} onpointermove={move} onpointerup={() => up(s)} onpointercancel={() => (drag = null)}
      onclick={(e) => { if (e.detail === 0) hear(s) }}
    ><Artwork trackId={s.id} size="fill" seed={s.artist} radius="var(--r-full)" />{#if odd}<span class="num">{i + 1}</span>{/if}</button>
    {#if odd}
      <div class={['label', { held: drag?.id === s.id && drag.moved }]} style:transform="translate({at.x - 76}px, {at.y + COVER / 2 + 8}px)">
        <b class="title" title={titleOf(s)}>{titleOf(s)}</b>
        <span class="title muted">{s.artist ?? 'Unknown artist'}</span>
        <button class="ghost" aria-pressed={picked.includes(s.id)} onclick={() => choose(s.id)}>{picked.includes(s.id) ? 'Put back' : 'Take out'} <kbd>⇧{i + 1}</kbd></button>
      </div>
    {/if}
  {/each}
  {/if}
</div>
<p class="verdict" role="status">
  {#if odd}
    {#if picked.length}<b>{titleOf(round.songs.find((s) => s.id === picked[0])!)}</b> isn’t {game.name}{:else}<span class="muted">Click a cover to listen, pull the odd one out of the circle</span>{/if}
  {:else if picked.length}
    <b>{verdict}</b>{borderline ? ', but only just' : ''}
  {:else}<span class="muted">Drag the song to where it lives, also anywhere between two genres.</span>{/if}
</p>
{#if !odd}
  <div class="lean" style:--a={hues?.a} style:--b={hues?.b}>
    {#if pair}
      <span>{pair.a.name}</span>
      <input type="range" min={LEAST} max={1 - LEAST} step="0.01" value={1 - pair.left} aria-label="Between {pair.a.name} and {pair.b.name}" aria-valuetext={verdict} oninput={(e) => lean(1 - e.currentTarget.valueAsNumber)} />
      <span>{pair.b.name}</span>
    {:else if picked.length}<span class="muted hint">Something else in it too? Click a second genre, and it moves next to this one.</span>{/if}
  </div>
{/if}
<section class="now" aria-label="Playing">
  <div><b title={titleOf(sounding)}>{titleOf(sounding)}</b><span class="muted">{sounding.artist ?? 'Unknown artist'}</span></div>
  <Waveform trackId={sounding.id} duration={sounding.duration_s ?? 0} position={here(sounding) ? player.time : null} getPosition={currentTime} animate={here(sounding) && player.playing} height={48}
    onseek={(t) => (here(sounding) ? seek(t) : play(sounding, { startAt: t, list: () => undefined }))} />
</section>

<style>
  .field {
    position: relative;
    touch-action: none;
  }
  svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .ring {
    transition: transform var(--slow) var(--ease);
  }
  .lens {
    animation: appear var(--slow) var(--ease) backwards;
    animation-delay: var(--fast);
  }
  .lens path {
    fill-opacity: 0.45;
  }
  .a {
    stop-color: var(--a);
  }
  .b {
    stop-color: var(--b);
  }
  @keyframes appear {
    from {
      opacity: 0;
    }
  }
  .halo {
    fill: var(--c);
    fill-opacity: 0.1;
    stroke: var(--c);
    stroke-opacity: 0.55;
    transition: fill-opacity var(--slow) var(--ease);
  }
  .core {
    fill: var(--c);
    fill-opacity: 0.08;
    transition: fill-opacity var(--slow) var(--ease);
  }
  .on .halo {
    fill-opacity: calc(0.1 + 0.18 * var(--part));
    stroke-opacity: 1;
  }
  .on .core {
    fill-opacity: calc(0.06 + 0.16 * var(--part));
  }
  .dot {
    fill: var(--c);
    fill-opacity: 0.55;
  }
  .home {
    position: absolute;
    display: grid;
    justify-items: center;
    gap: var(--s-3);
    top: 0;
    left: 0;
    transition: transform var(--slow) var(--ease);
  }
  .name {
    white-space: nowrap;
  }
  .name.on {
    background: var(--accent);
    color: var(--accent-text);
  }
  .genre {
    position: absolute;
    transform: translate(-50%, -50%);
    color: var(--muted);
    font-size: var(--t-4);
    font-weight: 600;
  }
  .record {
    position: absolute;
    top: 0;
    left: 0;
    width: var(--cover);
    height: var(--cover);
    padding: 0;
    border-radius: var(--r-full);
    background: none;
    box-shadow: var(--shadow);
    cursor: grab;
    touch-action: none;
    transition: transform var(--slow) var(--ease);
  }
  .record.held {
    cursor: grabbing;
    transition: none;
    z-index: 1;
  }
  .record.between {
    padding: var(--s-2);
    background: linear-gradient(to right, var(--a) calc(var(--left) - 25%), var(--b) calc(var(--left) + 25%));
  }
  .record.sounding {
    outline: 3px solid var(--accent);
    outline-offset: 3px;
  }
  .record :global(img) {
    pointer-events: none;
  }
  .num {
    position: absolute;
    right: 0;
    bottom: 0;
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border-radius: var(--r-full);
    background: var(--picture);
    color: var(--picture-text);
    font-size: var(--t-2);
  }
  text {
    fill: var(--muted);
    font-size: var(--t-1);
    text-anchor: middle;
  }
  .title {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .home .title {
    max-width: 132px;
    font-size: var(--t-1);
  }
  .label {
    position: absolute;
    top: 0;
    left: 0;
    display: grid;
    justify-items: center;
    width: 152px;
    font-size: var(--t-2);
    transition: transform var(--slow) var(--ease);
  }
  .label.held {
    transition: none;
  }
  .verdict {
    margin: 0;
    text-align: center;
    font-size: var(--t-4);
  }
  .lean {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: var(--s-4);
    height: 36px; /* always there: nothing below jumps */
  }
  .lean span:not(.hint) {
    flex: 1;
  }
  .lean span:first-child:not(.hint) {
    text-align: right;
  }
  .lean input {
    width: 320px;
    height: 36px;
    padding: 0;
    border: 0;
    background: none;
    appearance: none;
    cursor: pointer;
  }
  .lean input::-webkit-slider-runnable-track {
    height: var(--s-2);
    border-radius: var(--radius-sm);
    background: linear-gradient(to right, var(--a), var(--b));
  }
  .lean input::-moz-range-track {
    height: var(--s-2);
    border-radius: var(--radius-sm);
    background: linear-gradient(to right, var(--a), var(--b));
  }
  .lean input::-webkit-slider-thumb {
    appearance: none;
    width: 20px;
    height: 20px;
    margin-top: calc(var(--s-4) * -1);
    border-radius: var(--r-full);
    background: var(--text);
  }
  .lean input::-moz-range-thumb {
    width: 20px;
    height: 20px;
    border: 0;
    border-radius: var(--r-full);
    background: var(--text);
  }
  .lean input:focus-visible {
    outline: 2px solid var(--accent);
    border-radius: var(--radius-sm);
  }
  .now {
    display: grid;
    grid-template-columns: 260px minmax(0, 1fr);
    align-items: center;
    gap: var(--s-6);
  }
  .now div {
    display: grid;
    min-width: 0;
  }
  .now b,
  .now .muted {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
