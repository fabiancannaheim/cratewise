<script lang="ts" module>
  import type { Axis, Dim } from '../../lib/space/dims.svelte'
  type LandView = { key: string; name: string; x: Axis; y: Axis; cells: [number, number, number, number][] }
  /** What core/picture.py puts into the page. */
  export type Picture = {
    title: string
    light: boolean
    /** null: the numbers were left out, the cells only say how much more than others. */
    songs: number | null
    genres: { name: string; color: number }[]
    dims: Omit<Dim, 'group' | 'models' | 'step' | 'known'>[]
    views: LandView[]
  }
</script>

<script lang="ts">
  // The landscape as others get it (D-109): in the dialog to look at before, and in the page
  // that opens in any browser. Knows nothing but `data`, and asks nobody for anything.
  import { untrack } from 'svelte'
  import { prefersReducedMotion } from 'svelte/motion'
  import { place, project, type Camera } from '../../lib/space/camera'
  import { dim, dims, spanText, type Span } from '../../lib/space/dims.svelte'
  import { NX, NY, shape } from '../../lib/space/gl'
  import { axes, write } from '../../lib/space/label'
  import { paint } from '../../lib/space/paint'
  import ChartTip from './ChartTip.svelte'
  import Ground, { type Look } from './Ground.svelte'

  let { data, page = false }: { data: Picture; /** It is the whole page, not a part of the app. */ page?: boolean } = $props()

  let ground = $state() as ReturnType<typeof Ground>
  let chosen = $state('')
  let genre = $state(0) // 0: all music
  let hover = $state<[number, number] | null>(null)
  const reduced = $derived(prefersReducedMotion.current)
  const view = $derived(data.views.find((v) => v.key === chosen) ?? data.views[0])
  const only = $derived(genre <= data.genres.length ? genre : 0)
  const cells = $derived(only ? view.cells.filter((c) => c[3] === only) : view.cells)
  const color = (i: number) => (i < 8 ? `var(--series-${i + 1})` : 'var(--series-other)')
  const title = $derived(data.title || 'A music library')
  // The page has no server to ask for the names of the directions.
  $effect.pre(() => {
    if (page) dims.all = data.dims.map((d) => ({ ...d, group: 'facts', models: false, step: 0, known: 1 }))
  })
  const name = (key: string) => data.dims.find((d) => d.key === key)?.name ?? dim(key).name

  // ---- one land goes over into the other
  let before: Float32Array = new Float32Array(NX * NY * 3)
  let next: Float32Array = new Float32Array(NX * NY * 3)
  let morph = 1
  let first = true
  let tinted = 0
  let tint = 'var(--accent)'
  const soft = (t: number) => 1 - (1 - t) ** 3
  $effect(() => {
    const [now, v] = [cells, view]
    untrack(() => {
      const mid = next.map((x, i) => before[i] + (x - before[i]) * soft(morph))
      next = shape(now, v.x.steps, v.y.steps)
      before = first ? next : mid
      morph = first || reduced ? 1 : 0
      first = false
      ground.setLand(next, before)
      ground.wake()
    })
  })
  $effect(() => {
    if (only) tint = color(data.genres[only - 1].color)
    ground.wake()
  })
  $effect(() => {
    void hover
    ground.wake()
  })

  // ---- the page opens with one look around, then it stands still
  const LOOK = 5
  let since = page ? 0 : LOOK
  const around = (t: number) => 0.5 * Math.sin((Math.min(t, LOOK) / LOOK) * Math.PI * 2) * (1 - Math.min(t, LOOK) / LOOK)
  function step(dt: number) {
    morph = Math.min(1, morph + dt * 1.6)
    const goal = only ? 1 : 0
    tinted = reduced ? goal : tinted + (goal - tinted) * (1 - Math.exp(-7 * dt))
    if (Math.abs(goal - tinted) < 0.01) tinted = goal
    const was = around(since)
    since = reduced ? LOOK : Math.min(LOOK, since + dt)
    return {
      moves: morph < 1 || tinted !== goal || since < LOOK,
      yaw: around(since) - was,
      scene: { morph: soft(morph), tint: paint(tint), tinted, hover },
    }
  }
  function mark(g: CanvasRenderingContext2D, c: Camera, look: Look) {
    axes(g, c, look, view.x, view.y)
  }

  // ---- in words
  /** The steps around a place: the land is soft, so one fine step alone would often say 0 on a hill. */
  const near = (a: Axis, t: number): Span => {
    const i = Math.max(0, Math.min(a.steps - 1, Math.floor(t * a.steps)))
    return a.steps < 20 ? [i, i] : [Math.max(0, i - 1), Math.min(a.steps - 1, i + 1)]
  }
  const count = $derived.by(() => {
    const out = new Map<number, number>()
    for (const [i, j, n] of cells) out.set(j * 1000 + i, (out.get(j * 1000 + i) ?? 0) + n)
    return out
  })
  const songs = (n: number) => `${n.toLocaleString('en')} ${n === 1 ? 'song' : 'songs'}`
  const sum = $derived(cells.reduce((n, c) => n + c[2], 0))
  const highest = $derived([...count].reduce((a, b) => (b[1] > a[1] ? b : a), [0, 0]))
  const where = (i: Span, j: Span) => `${spanText(view.x, i)} · ${spanText(view.y, j)}`
  const inside = (i: Span, j: Span) => cells.reduce((n, c) => (c[0] >= i[0] && c[0] <= i[1] && c[1] >= j[0] && c[1] <= j[1] ? n + c[2] : n), 0)
  const one = (i: number): Span => [i, i]
  const summary = $derived(`${name(view.x.key)} across, ${name(view.y.key).toLowerCase()} to the back. The highest place: ${where(one(highest[0] % 1000), one(Math.floor(highest[0] / 1000)))}.`)
  const facts = $derived([view.name, only ? data.genres[only - 1].name : '', data.songs === null ? '' : songs(only ? sum : data.songs)].filter(Boolean).join(' · '))

  /** The picture as it stands now, with its title, as an image. */
  export function image(w: number, h: number): Promise<Blob | null> {
    const made = ground.image(w / 2, h / 2, 2, 110)
    if (!made) return Promise.resolve(null)
    const { canvas, look } = made
    const g = canvas.getContext('2d')!
    g.textAlign = 'left'
    g.font = `700 30px ${look.font}`
    let text = title
    while (g.measureText(text).width > w / 2 - 56 && text.length > 1) text = `${text.replace(/…$/, '').slice(0, -1).trimEnd()}…`
    write(g, look, text, 28, 40, look.text)
    g.font = `15px ${look.font}`
    write(g, look, facts, 28, 70, look.muted)
    g.textAlign = 'right'
    g.font = `600 13px ${look.font}`
    write(g, look, 'Cratewise', w / 2 - 24, h / 2 - 22, look.muted)
    return new Promise((done) => canvas.toBlob(done, 'image/png'))
  }
</script>

<div class={{ shared: true, page }}>
  <div class="head">
    <svelte:element this={page ? 'h1' : 'h3'} class="title">{title}</svelte:element>
    <p>{facts}</p>
  </div>
  <div class="choose">
    {#if data.views.length > 1}
      <div class="chips" role="group" aria-label="View">
        {#each data.views as v (v.key)}
          <button class="ghost" aria-pressed={v === view} onclick={() => (chosen = v.key)}>{v.name}</button>
        {/each}
      </div>
    {/if}
    {#if data.genres.length}
      <div class="chips" role="group" aria-label="Which music">
        <button class="ghost" aria-pressed={!only} onclick={() => (genre = 0)}>All music</button>
        {#each data.genres as g, i (g.name)}
          <button class="ghost" aria-pressed={only === i + 1} onclick={() => (genre = i + 1)}><i style:background={color(g.color)}></i>{g.name}</button>
        {/each}
      </div>
    {/if}
  </div>
  <Ground bind:this={ground} free front={0.55} {step} {mark} onpoint={(uv) => (hover = uv)} onpress={(uv) => (hover = uv)} role="img" aria-label="Landscape: {title}. {summary}">
    {#snippet tip(c, width)}
      {#if hover}
        {@const [i, j] = [near(view.x, hover[0]), near(view.y, hover[1])]}
        {@const [x, y] = project(c, place(hover[0], hover[1], ground.heightAt(...hover)))}
        <ChartTip {x} y={Math.max(34, y - 16)} {width}>{#if data.songs !== null}<b>{songs(inside(i, j))}</b>{' · '}{/if}{where(i, j)}</ChartTip>
      {/if}
    {/snippet}
  </Ground>
  <p class="foot">
    <span>{name(view.x.key)} across, {name(view.y.key).toLowerCase()} to the back. The higher, the more songs.</span>
    {#if page}<span>Made with <b>Cratewise</b></span>{/if}
  </p>
</div>

<style>
  .shared {
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
    height: 100%;
    min-width: 0;
    background: var(--bg);
  }
  .page {
    padding: var(--s-7) var(--s-7) var(--s-5);
    box-sizing: border-box;
  }
  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--s-2) var(--s-6);
  }
  .title {
    margin: 0;
    font-size: var(--t-4);
    font-weight: 700;
    overflow-wrap: anywhere;
  }
  .page .title {
    font-size: var(--t-6);
    line-height: 1.1;
  }
  p {
    margin: 0;
    color: var(--muted);
  }
  .choose {
    display: grid;
    gap: var(--s-2);
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .chips i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }
  .chips button[aria-pressed='true'] {
    background: var(--surface-3);
    color: var(--text);
  }
  @media (max-width: 700px) {
    .page {
      padding: var(--s-6);
    }
    .page .title {
      font-size: var(--t-5);
    }
    /* One line each, to push along with the finger: the land needs the room. */
    .page .chips {
      flex-wrap: nowrap;
      overflow-x: auto;
      scrollbar-width: none;
    }
    .page .chips button {
      flex: none;
    }
  }
  .foot {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--s-2) var(--s-6);
    font-size: var(--t-2);
  }
</style>
