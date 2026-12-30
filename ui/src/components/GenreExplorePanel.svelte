<script lang="ts">
  // Beside the genre universe: the song you picked (cover, play, details) and the
  // profile of the genre you're in: tempo, keys, decades, artists. Everything links on
  // to the Library with that filter.
  import type { Snippet } from 'svelte'
  import { ArrowRight, Shuffle } from '@lucide/svelte'
  import { api, type Counted } from '../lib/api'

  import { duration } from '../lib/format'
  import { genreState, type GenreNode } from '../lib/genres.svelte'
  import { player } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import KeyWheel from './KeyWheel.svelte'
  import PlayCover from './PlayCover.svelte'
  import SomethingOff from './SomethingOff.svelte'
  import RangeBars from './charts/RangeBars.svelte'
  import { bins } from '../lib/facets.svelte'
  import type { Star } from './charts/GenreUniverse.svelte'

  type Stats = {
    tracks: number
    bpm: Counted<number>[]
    keys: Counted<string>[]
    years: Counted<number>[]
    artists: Counted<string>[]
    labels: Counted<string>[]
  }

  let {
    focus,
    star,
    total,
    noGenre,
    byId,
    onplay,
    onshuffle,
    children,
  }: {
    focus: number | null
    star: Star | null
    total: number
    noGenre: number
    /** The world's counts instead of mine. */
    byId?: Map<number, GenreNode>
    onplay: (s: Star) => void
    onshuffle: () => void
    /** The way on: what is inside. Before the charts, so it is never below the picture. */
    children?: Snippet
  } = $props()

  const g = $derived(focus ? (byId ?? genreState.byId).get(focus) : undefined)
  let stats = $state<Stats | null>(null)
  let statsFor = $state<number | null>(null)

  $effect(() => {
    const id = focus
    const layer = byId ? 'public' : 'shown'
    if (!id) {
      stats = null
      statsFor = null
      return
    }
    api
      .get<Stats>(`/api/genres/${id}/stats`, { layer })
      .then((s) => {
        if (focus === id) {
          stats = s
          statsFor = id
        }
      })
      .catch(() => (stats = null))
  })

  const keyCounts = $derived(stats ? Object.fromEntries(stats.keys.map((k) => [k.value, k.n])) : null)
  const bpmTop = $derived.by(() => {
    if (!stats?.bpm.length) return null
    const best = [...stats.bpm].sort((a, b) => b.n - a.n)[0]
    return best.value
  })
  const decades = $derived.by(() => {
    const m = new Map<number, number>()
    for (const y of stats?.years ?? []) m.set(Math.floor(y.value / 10) * 10, (m.get(Math.floor(y.value / 10) * 10) ?? 0) + y.n)
    return [...m.entries()].sort((a, b) => a[0] - b[0])
  })
  const decadeMax = $derived(Math.max(1, ...decades.map((d) => d[1])))
  const playingThis = $derived(!!star && player.track?.id === star.id && player.playing)
</script>

<div class="panel">
  {#if star}
    <section class="song" aria-label="Picked song">
      <PlayCover trackId={star.art ? star.id : null} seed={star.artist} size={104} name={star.title} on={playingThis} onclick={() => onplay(star)} />
      <div class="meta">
        <strong class="title">{star.title}</strong>
        {#if star.mix}<span class="muted">{star.mix}</span>{/if}
        <span>{star.artist || 'Unknown artist'}</span>
        <span class="facts muted">
          {#if star.bpm}{Math.round(star.bpm)} BPM{/if}
          {#if star.key}<KeyChip code={star.key} size="sm" />{/if}
          {#if star.duration}{duration(star.duration)}{/if}
        </span>
        <EnergyMeter value={star.energy} />
        <a href={href('library', { track: star.id })}>Show in the library</a>
        {#if !byId}{#key star.id}<SomethingOff song={star.id} />{/key}{/if}
      </div>
    </section>
  {/if}

  {#if g}
    <section class="profile">
      <h3>{g.name}</h3>
      <p class="muted">
        {g.tracks.toLocaleString()} song{g.tracks === 1 ? '' : 's'}{#if g.parents.length > 1}, under {g.parents.map((p) => genreState.byId.get(p)?.name).join(' and ')}{/if}
      </p>
      <div class="btns">
        <a class="button primary" href={href('genres', { g: g.id })}>Open {g.name} <ArrowRight size={15} /></a>
        <button onclick={onshuffle}><Shuffle size={15} /> Surprise me</button>
        {#if !byId && g.tracks}{#key g.id}<SomethingOff big genres={[g]} />{/key}{/if}
      </div>

      {@render children?.()}

      {#if stats && statsFor === g.id && stats.tracks}
        {#if stats.bpm.length}
          <h4>Tempo {#if bpmTop}<span class="muted small">· most at {bpmTop} BPM</span>{/if}</h4>
          <RangeBars
            data={bins(stats.bpm, stats.bpm)}
            height={110}
            label="{g.name}: tempo"
            name={(x) => `${x} BPM`}
            color={() => 'var(--wave-low)'}
            mirror
            onselect={(r) => r && navigate('library', { genre: String(g.id), bpm_min: String(r[0] - 0.5), bpm_max: String(r[1] + 0.49) })}
          />
        {/if}
        {#if stats.keys.length}
          <h4>Keys</h4>
          <div class="wheel">
            <KeyWheel counts={keyCounts} size={190} onpick={(code) => navigate('library', { genre: String(g.id), key: code })} />
          </div>
        {/if}
        {#if decades.length > 1}
          <h4>Decades</h4>
          <ul class="decades" aria-label="Songs per decade">
            {#each decades as [d, n] (d)}
              <li>
                <span class="small">{d}s</span>
                <span class="bar"><span style:width={`${(n / decadeMax) * 100}%`}></span></span>
                <span class="small muted num">{n}</span>
              </li>
            {/each}
          </ul>
        {/if}
        {#if stats.artists.length}
          <h4>Artists you have most of</h4>
          <p class="chips">
            {#each stats.artists.slice(0, 6) as a (a.value)}
              <a class="chip" href={href('library', { genre: g.id, q: a.value })}>{a.value} <span class="muted">{a.n}</span></a>
            {/each}
          </p>
        {/if}
      {/if}
    </section>
  {:else if focus === 0}
    <section class="profile">
      <h3>No genre</h3>
      <p class="muted">{noGenre.toLocaleString()} song{noGenre === 1 ? ' has' : 's have'} no genre yet.</p>
      <div class="btns">
        <a class="button primary" href={href('review', { kind: 'genre' })}>See suggestions <ArrowRight size={15} /></a>
        <button onclick={onshuffle}><Shuffle size={15} /> Surprise me</button>
      </div>
    </section>
  {:else}
    <section class="profile">
      <h3>{total.toLocaleString()} songs</h3>
      <p class="muted">Every dot is a song, brighter with more energy. Click a genre to fly in, a dot to hear it.</p>
      <div class="btns"><button class="primary" onclick={onshuffle}><Shuffle size={15} /> Surprise me</button></div>
    </section>
  {/if}
  {#if !g}{@render children?.()}{/if}
</div>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    min-width: 0;
  }
  .song {
    display: flex;
    gap: var(--s-5);
  }
  .meta {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    min-width: 0;
  }
  .title {
    overflow-wrap: anywhere;
  }
  .facts {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
  }
  .profile h3 {
    margin: var(--s-1) 0 var(--s-2);
    font-size: var(--t-5);
    line-height: 1.2;
  }
  .profile h4 {
    margin: var(--s-6) 0 var(--s-2);
    font-size: var(--t-3);
  }
  .profile p {
    margin: var(--s-2) 0;
  }
  .btns {
    display: flex;
    gap: var(--s-3);
    flex-wrap: wrap;
    margin-top: var(--s-4);
  }
  .wheel {
    display: flex;
    justify-content: center;
  }
  .decades {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--s-2);
  }
  .decades li {
    display: grid;
    grid-template-columns: 3.2rem 1fr 2.5rem;
    gap: var(--s-3);
    align-items: center;
  }
  .bar {
    height: 8px;
    background: var(--surface-3);
    border-radius: var(--radius-sm);
    overflow: hidden;
  }
  .bar span {
    display: block;
    height: 100%;
    background: var(--wave-mid);
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .chip {
    font-size: var(--t-2);
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
    min-height: var(--control);
    padding: 0 var(--s-5);
    border-radius: var(--r-full);
    background: var(--surface-3);
    color: var(--text);
    text-decoration: none;
  }
  .chip:hover {
    background: var(--surface-4);
  }
</style>
