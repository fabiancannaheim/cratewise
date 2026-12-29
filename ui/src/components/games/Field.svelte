<script lang="ts">
  // A round as a field (D-120): the genres are circles that overlap, and where the song is put down is the answer.
  // Well inside: it lives there. Near the rim: only just. Where two circles meet: both. In "Odd one out" the songs lie in
  // one circle and the odd one is pulled out of it. Everything also works by clicking a circle or a song, and by keys.
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { familySlots, genreState, seriesColor, slotOf } from '../../lib/genres.svelte'
  import { titleOf, type RoundProps, type Song } from '../../lib/games'
  import Artwork from '../Artwork.svelte'
  import PlayCover from '../PlayCover.svelte'
  import Waveform from '../Waveform.svelte'

  let { game, round, picked, borderline, onpick, hear }: RoundProps = $props()
  const H = 500
  const COVER = $derived(game.kind === 'odd' ? 104 : 76)
  const RIM = 0.72 // nearer to the rim than this: only just
  let width = $state(0)
  const odd = $derived(game.kind === 'odd')
  const here = (s: Song) => player.track?.id === s.id
  const colours = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const colour = (id: number | null) => (id === null || !genreState.byId.has(id) ? 'var(--series-other)' : seriesColor(slotOf(id, colours, genreState.byId)))

  type Point = { x: number; y: number }
  type Ring = Point & { id: number; name: string; r: number; song: Song | null }
  const rings = $derived.by((): Ring[] => {
    if (odd) return [{ id: game.genre_id ?? 0, name: game.name, x: width / 2, y: H / 2, r: H / 2 - 4, song: null }]
    const n = round.homes.length
    const gap = Math.min(width / (n + 0.28), 275)
    const r = Math.min(gap * 0.64, 176)
    return round.homes.map((h, i) => ({ ...h, x: width / 2 + (i - (n - 1) / 2) * gap, y: H - r - 4, r }))
  })
  // A dot for so many songs of the genre: how big it is can be seen. Always in the same places.
  function dots(g: Ring): Point[] {
    const n = Math.min(90, Math.ceil((genreState.byId.get(g.id)?.tracks ?? 0) / 5))
    return Array.from({ length: n }, (_, i) => {
      const a = i * 2.39996 + g.id
      const d = g.r * 0.94 * Math.sqrt((i + 0.5) / n)
      return { x: g.x + d * Math.cos(a), y: g.y + d * Math.sin(a) }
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
    const x = on.reduce((n, g) => n + g.x, 0) / on.length
    const down = borderline ? -on[0].r * 0.86 : on.length > 1 ? 0 : -on[0].r * 0.4
    return { x, y: on[0].y + down }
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
    onpick(inside.map((g) => g.id), inside.length === 1 && distance(at, inside[0]) > inside[0].r * RIM)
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
  const verdict = $derived(picked.map((id) => rings.find((g) => g.id === id)?.name).join(' and also '))
  const all = $derived([...round.songs, ...round.homes.map((h) => h.song)])
  const sounding = $derived(all.find(here) ?? round.songs[0])
</script>

<div class="field" bind:clientWidth={width} style:height="{H}px" style:--cover="{COVER}px">
  {#if width}
  <svg viewBox="0 0 {width} {H}" aria-hidden="true">
    {#each rings as g (g.id)}
      {@const on = !odd && picked.includes(g.id)}
      <g style:--c={colour(g.id)} class={{ on }}>
        <circle class="halo" cx={g.x} cy={g.y} r={g.r} />
        {#if !odd}
          <circle class="core" cx={g.x} cy={g.y} r={g.r * RIM} />
          <text x={g.x} y={g.y - g.r * 0.8}>only just</text>
          <text x={g.x} y={g.y - g.r * 0.52}>yes</text>
        {/if}
        {#each dots(g) as d, i (i)}<circle class="dot" cx={d.x} cy={d.y} r="1.8" />{/each}
      </g>
    {/each}
  </svg>
  {#if odd}
    <span class="genre" style:left="{rings[0].x}px" style:top="{H - 60}px">{game.name}</span>
  {:else}
    {#each rings as g, i (g.id)}
      <div class="home" style:left="{g.x}px" style:top="{g.y - g.r * 0.08}px" style:width="{g.r * 1.3}px">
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
      class={['record', { held: drag?.id === s.id && drag.moved, out: odd && picked.includes(s.id), sounding: here(s) && player.playing }]}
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
  {:else}<span class="muted">Put the song where it lives. Where two circles meet, it is both.</span>{/if}
</p>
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
    fill-opacity: 0.2;
    stroke-opacity: 1;
  }
  .on .core {
    fill-opacity: 0.18;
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
    transform: translate(-50%, 0);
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
