<script lang="ts">
  // Beside the genre universe: the song you picked (cover, play, details) and the
  // profile of the genre you're in: tempo, keys, decades, artists. Everything links on
  // to the Library with that filter.
  import { Music, Library, Pause, Play, Shuffle } from '@lucide/svelte'
  import { api, type Counted } from '../lib/api'

  import { duration } from '../lib/format'
  import { genreState, pathOf } from '../lib/genres.svelte'
  import { player } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import KeyWheel from './KeyWheel.svelte'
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
    onplay,
    onshuffle,
  }: {
    focus: number | null
    star: Star | null
    total: number
    noGenre: number
    onplay: (s: Star) => void
    onshuffle: () => void
  } = $props()

  const g = $derived(focus ? genreState.byId.get(focus) : undefined)
  let stats = $state<Stats | null>(null)
  let statsFor = $state<number | null>(null)

  $effect(() => {
    const id = focus
    if (!id) {
      stats = null
      statsFor = null
      return
    }
    api
      .get<Stats>(`/api/genres/${id}/stats`)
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
    <section class="song card" aria-label="Picked song">
      <div class="art">
        {#if star.art}
          <img src={`/api/tracks/${star.id}/artwork?size=256`} alt="" width="96" height="96" />
        {:else}
          <div class="noart" aria-hidden="true"><Music size={32} /></div>
        {/if}
        <button class="playbtn" onclick={() => onplay(star)} aria-label={playingThis ? 'Pause' : `Play ${star.title}`}>
          {#if playingThis}<Pause size={18} />{:else}<Play size={18} />{/if}
        </button>
      </div>
      <div class="meta">
        <strong class="title">{star.title}</strong>
        {#if star.mix}<span class="muted small">{star.mix}</span>{/if}
        <span class="small">{star.artist || 'Unknown artist'}</span>
        <span class="facts small muted">
          {#if star.bpm}{Math.round(star.bpm)} BPM{/if}
          {#if star.key}<KeyChip code={star.key} size="sm" />{/if}
          {#if star.duration}{duration(star.duration)}{/if}
        </span>
        <EnergyMeter value={star.energy} />
        <a class="small" href={href('library', { track: star.id })}>Open in Library</a>
      </div>
    </section>
  {/if}

  {#if g}
    <section class="profile">
      <p class="muted small crumb">{pathOf(g.id, genreState.byId).slice(0, -1).map((n) => n.name).join(' › ') || 'Top level'}</p>
      <h3>{g.name}</h3>
      <p class="small">
        <strong>{g.tracks.toLocaleString()}</strong> songs in or below{g.direct ? ` · ${g.direct.toLocaleString()} directly` : ''}
        {#if g.parents.length > 1}<br /><span class="muted">Also under {g.parents.map((p) => genreState.byId.get(p)?.name).join(' and ')}</span>{/if}
      </p>
      {#if g.description}<p class="small muted">{g.description}</p>{/if}
      <div class="btns">
        <button class="small" onclick={onshuffle}><Shuffle size={13} /> Surprise me</button>
        <a class="button small" href={href('library', { genre: g.id })}><Library size={13} /> All songs</a>
        <a class="button small" href={href('genres', { g: g.id })}>Genre page</a>
      </div>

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
      <p class="small"><strong>{noGenre.toLocaleString()}</strong> songs without a genre yet. Map their tags or pick genres in the Library.</p>
      <div class="btns"><button class="small" onclick={onshuffle}><Shuffle size={13} /> Surprise me</button></div>
    </section>
  {:else}
    <section class="profile">
      <h3>{total.toLocaleString()} songs</h3>
      <p class="small muted">
        Every bubble is a genre of your own tree, every dot a song: brighter dots have more energy. Click a bubble to fly in,
        a dot to play it; scroll or pinch to zoom, drag to look around. Up close, songs show their covers.
      </p>
      <div class="btns"><button class="small" onclick={onshuffle}><Shuffle size={13} /> Surprise me</button></div>
    </section>
  {/if}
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
    padding: var(--s-5);
  }
  .art {
    position: relative;
    flex: none;
    width: 96px;
    height: 96px;
  }
  .art img,
  .noart {
    width: 96px;
    height: 96px;
    border-radius: var(--radius-lg);
    object-fit: cover;
    display: block;
  }
  .noart {
    display: grid;
    place-items: center;
    background: var(--surface-3);
    color: var(--muted);
    font-size: var(--t-7);
  }
  .playbtn {
    position: absolute;
    right: 6px;
    bottom: 6px;
    width: 34px;
    height: 34px;
    border-radius: 50%;
    padding: 0;
    display: grid;
    place-items: center;
    background: var(--accent);
    color: var(--accent-text);
    border: 0;
    box-shadow: var(--shadow-sm);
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
  }
  .profile h4 {
    margin: var(--s-5) 0 var(--s-2);
    font-size: var(--t-2);
  }
  .profile p {
    margin: var(--s-2) 0;
  }
  .crumb {
    margin: 0;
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
    padding: var(--s-1) var(--s-4);
    border-radius: var(--r-full);
    background: var(--surface-3);
    color: var(--text);
    text-decoration: none;
  }
  .chip:hover {
    background: var(--surface-4);
  }
</style>
