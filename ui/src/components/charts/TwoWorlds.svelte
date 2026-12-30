<script lang="ts">
  // My ears and the world (D-128): left what I call my songs, right what the file and Discogs call them. A ribbon is as wide
  // as it has songs. Where both say the same it stays quiet; where they part ways it shines. Click a ribbon to hear its songs.
  import type { Compared } from '../../lib/genres.svelte'

  type Flow = Compared['flows'][number]
  let { flows, colour, picked, onpick }: {
    flows: Flow[]
    colour: (genre: number) => string
    picked: string | null
    onpick: (f: Flow) => void
  } = $props()

  const uid = $props.id()
  const LEAST = 28 // a name needs so much height
  const GAP = 8
  const SIDE = 190
  let width = $state(0)
  let hot = $state<string | null>(null)
  const keyOf = (f: Flow) => `${f.mine.id}-${f.world.id}`

  type Box = { id: number; name: string; songs: number; y: number; h: number }
  const songs = $derived(flows.reduce((n, f) => n + f.songs, 0))
  const unit = $derived(Math.max(1.5, Math.min(14, 420 / Math.max(1, songs))))

  function column(side: 'mine' | 'world', order: (id: number) => number): Map<number, Box> {
    const all = new Map<number, Box>()
    for (const f of flows) {
      const b = all.get(f[side].id) ?? { ...f[side], songs: 0, y: 0, h: 0 }
      b.songs += f.songs
      all.set(b.id, b)
    }
    let y = 0
    for (const b of [...all.values()].sort((a, c) => order(a.id) - order(c.id) || c.songs - a.songs || a.name.localeCompare(c.name))) {
      b.y = y
      b.h = Math.max(LEAST, b.songs * unit)
      y += b.h + GAP
    }
    return all
  }
  const left = $derived(column('mine', () => 0))
  // The world's genres lie where most of their songs come from: fewer ribbons cross.
  const right = $derived(
    column('world', (id) => {
      let sum = 0
      let n = 0
      for (const f of flows) if (f.world.id === id) {
        const b = left.get(f.mine.id)!
        sum += (b.y + b.h / 2) * f.songs
        n += f.songs
      }
      return sum / n
    }),
  )
  const bottom = (m: Map<number, Box>) => Math.max(0, ...[...m.values()].map((b) => b.y + b.h))
  const height = $derived(Math.max(bottom(left), bottom(right)))
  const shift = (m: Map<number, Box>) => (height - bottom(m)) / 2

  const ribbons = $derived.by(() => {
    const used = { mine: new Map<number, number>(), world: new Map<number, number>() }
    const place = (side: 'mine' | 'world', boxes: Map<number, Box>, f: Flow) => {
      const b = boxes.get(f[side].id)!
      const from = used[side].get(b.id) ?? (b.h - b.songs * unit) / 2
      used[side].set(b.id, from + f.songs * unit)
      return b.y + from + shift(boxes)
    }
    const at = (f: Flow) => right.get(f.world.id)!.y
    const from = (f: Flow) => left.get(f.mine.id)!.y
    const starts = new Map([...flows].sort((a, b) => at(a) - at(b)).map((f) => [keyOf(f), place('mine', left, f)]))
    const ends = new Map([...flows].sort((a, b) => from(a) - from(b)).map((f) => [keyOf(f), place('world', right, f)]))
    const a = SIDE
    const b = width - SIDE
    const m = (a + b) / 2
    return flows.map((f) => {
      const h = f.songs * unit
      const [y, z] = [starts.get(keyOf(f))!, ends.get(keyOf(f))!]
      return { f, key: keyOf(f), d: `M${a} ${y}C${m} ${y} ${m} ${z} ${b} ${z}V${z + h}C${m} ${z + h} ${m} ${y + h} ${a} ${y + h}Z` }
    })
  })
  const lit = $derived(hot ?? picked)
  const touches = (side: 'mine' | 'world', id: number) => !!lit && flows.some((f) => keyOf(f) === lit && f[side].id === id)
</script>

<div class="two" bind:clientWidth={width} style:height="{height}px" style:--side="{SIDE}px">
  {#if width}
    <svg {width} {height} role="group" aria-label="What I call my songs, and what the world calls them">
      {#each ribbons as r (r.key)}
        <linearGradient id="{uid}-{r.key}"><stop offset="0" style:stop-color={colour(r.f.mine.id)} /><stop offset="1" style:stop-color={colour(r.f.world.id)} /></linearGradient>
        <path d={r.d} fill="url(#{uid}-{r.key})" class={[r.f.kind, { lit: lit === r.key, off: lit && lit !== r.key }]}
          role="button" tabindex="0" aria-pressed={picked === r.key}
          aria-label="I say {r.f.mine.name}, the world says {r.f.world.name}: {r.f.songs} {r.f.songs === 1 ? 'song' : 'songs'}"
          onclick={() => onpick(r.f)} onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); onpick(r.f) } }}
          onpointerenter={() => (hot = r.key)} onpointerleave={() => (hot = null)} onfocus={() => (hot = r.key)} onblur={() => (hot = null)} />
      {/each}
    </svg>
    {#each [[left, 'mine'], [right, 'world']] as [Map<number, Box>, 'mine' | 'world'][] as [boxes, side] (side)}
      {#each [...boxes.values()] as b (b.id)}
        <span class={['box', side, { on: touches(side, b.id) }]} style:top="{b.y + shift(boxes)}px" style:height="{b.h}px" style:--c={colour(b.id)} title={b.name}><b>{b.name}</b> <i>{b.songs}</i></span>
      {/each}
    {/each}
  {/if}
</div>

<style>
  .two {
    position: relative;
  }
  svg {
    display: block;
  }
  path {
    cursor: pointer;
    transition: opacity var(--fast) var(--ease);
  }
  .same {
    opacity: 0.22;
  }
  .close {
    opacity: 0.4;
  }
  .different {
    opacity: 0.75;
  }
  .off {
    opacity: 0.12;
  }
  .lit {
    opacity: 1;
  }
  path:focus-visible {
    outline: none;
    stroke: var(--text);
    stroke-width: 2;
  }
  .box {
    position: absolute;
    display: flex;
    align-items: center;
    gap: var(--s-3);
    width: calc(var(--side) - var(--s-3));
    padding: 0 var(--s-4);
    pointer-events: none;
  }
  .box b {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 400;
  }
  .box.on b {
    font-weight: 700;
  }
  .box i {
    color: var(--muted);
    font-style: normal;
  }
  .mine {
    left: 0;
    justify-content: flex-end;
    border-right: 4px solid var(--c);
  }
  .world {
    right: 0;
    border-left: 4px solid var(--c);
  }
</style>
