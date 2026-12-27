<script lang="ts">
  import { AudioLines } from '@lucide/svelte'
  // The library as pictures, connected to the list below: every chart is a filter, and every
  // filter changes every chart. `full` is the Explore view with the song map.
  import { formatColor, FORMAT_ORDER, QUALITY_COLOR, QUALITY_ORDER } from '../lib/charts'
  import {
    bins, bpmChange, bpmRange, byValue, energyChange, energyRange, energyText, facets, yearChange, yearRange,
  } from '../lib/facets.svelte'
  import { VERDICTS } from '../lib/format'
  import { href } from '../lib/router.svelte'
  import { labelState, loadLabels } from '../lib/labels.svelte'
  import GenreRings from './charts/GenreRings.svelte'
  import LabelFlow from './charts/LabelFlow.svelte'
  import MoodBloom from './charts/MoodBloom.svelte'
  import PickBars from './charts/PickBars.svelte'
  import RangeBars from './charts/RangeBars.svelte'
  import SongMap, { type Area } from './charts/SongMap.svelte'
  import KeyWheel from './KeyWheel.svelte'

  let {
    params,
    query,
    full = false,
    reload = 0,
    update,
    onopen,
  }: {
    params: URLSearchParams
    query: string
    full?: boolean
    reload?: number
    update: (changes: Record<string, string | null>) => void
    onopen: (id: number) => void
  } = $props()

  // How the song map is arranged; kept for the next visit.
  const MAP_KEY = 'cratewise.song-map'
  let mapBy = $state<'tempo' | 'sound'>(localStorage.getItem(MAP_KEY) === 'sound' ? 'sound' : 'tempo')
  let heard = $state<number | null>(null)
  function arrange(by: 'tempo' | 'sound') {
    mapBy = by
    localStorage.setItem(MAP_KEY, by)
  }
  const area = $derived.by((): Area | null => {
    const v = (params.get('sound_box') ?? '').split(',').map(Number)
    return v.length === 4 && v.every(Number.isFinite) ? (v as Area) : null
  })

  $effect(() => {
    if (full) void loadLabels()
  })
  let midW = $state(330)
  let midH = $state(330)

  const all = $derived(facets.all)
  const now = $derived(facets.now)
  const list = (k: string) => (params.get(k) ?? '').split(',').filter(Boolean)
  const counts = (list?: { value: number; n: number }[]) => new Map((list ?? []).map((d) => [d.value, d.n]))
  const feelAll = $derived(counts(all?.feel))
  const feelNow = $derived(counts(now?.feel))
  const feels = $derived(list('feel').map(Number))
  const labelsOf = (key: string) => labelState.lists.find((s) => s.key === key)?.labels ?? []
  const keyParam = $derived(params.has('compatible_with') ? 'compatible_with' : 'key')
  const genreIds = $derived([...list('genre'), ...list('genre_only')].map(Number).filter(Boolean))

  function toggle(name: string, value: string) {
    const have = list(name)
    update({ [name]: (have.includes(value) ? have.filter((v) => v !== value) : [...have, value]).join(',') || null })
  }
  function toggleGenre(id: number) {
    if (list('genre_only').includes(String(id))) toggle('genre_only', String(id))
    else update({ genre_none: null, genre: (genreIds.includes(id) ? list('genre').filter((v) => v !== String(id)) : [...list('genre'), String(id)]).join(',') || null })
  }

  const energies = Array.from({ length: 5 }, (_, i) => `var(--energy-${i + 1})`)
  const formats = $derived.by(() => {
    const a = byValue(all?.format)
    const n = byValue(now?.format)
    const known = FORMAT_ORDER.filter((f) => a[f])
    return [...known, ...Object.keys(a).filter((f) => !known.includes(f))].map((f) => ({
      value: f, label: f.toUpperCase(), all: a[f], now: n[f] ?? 0, color: formatColor(f),
    }))
  })
  const quality = $derived.by(() => {
    const a = byValue(all?.quality)
    const n = byValue(now?.quality)
    return QUALITY_ORDER.filter((q) => a[q]).map((q) => ({
      value: q, label: VERDICTS[q]?.label ?? q, all: a[q], now: n[q] ?? 0, color: QUALITY_COLOR[q],
    }))
  })
  const tempos = $derived(all && now ? bins(all.bpm, now.bpm) : [])
  const years = $derived(all && now ? bins(all.year, now.year) : [])
  const genreCounts = $derived(new Map((now?.genre ?? []).map((g) => [g.value, g.n])))
  const missing = $derived((all?.total ?? 0) - (all?.bpm.reduce((s, b) => s + b.n, 0) ?? 0))
</script>

{#snippet tempo(height: number)}
  <RangeBars
    data={tempos}
    selected={bpmRange(params)}
    onselect={(r) => update(bpmChange(r))}
    label="Tempo"
    name={(x) => `${x} BPM`}
    color={() => 'var(--wave-low)'}
    mirror
    {height}
  />
{/snippet}
{#snippet year(height: number)}
  {#if years.length}
    <RangeBars
      data={years}
      selected={yearRange(params)}
      onselect={(r) => update(yearChange(r))}
      label="Year released"
      color={() => 'var(--wave-mid)'}
      every={years.length > 40 ? 10 : 5}
      {height}
    />
  {:else}<p class="faint">No year tags.</p>{/if}
{/snippet}
{#snippet energy(height: number)}
  <RangeBars
    data={bins(all!.energy, now!.energy, 0, 9)}
    selected={energyRange(params)}
    onselect={(r) => update(energyChange(r))}
    label="Energy"
    name={(x) => `energy ${energyText([x, x])}`}
    color={(x) => energies[Math.floor(x / 2)]}
    every={3}
    ticks={(x) => (x === 0 ? 'calm' : x === 9 ? 'intense' : '')}
    {height}
  />
{/snippet}
{#snippet wheel(size: number)}
  <KeyWheel counts={byValue(now!.key)} selected={list(keyParam)} onpick={(k) => toggle(keyParam, k)} {size} />
{/snippet}
{#snippet genres(size: number, rows: number)}
  <GenreRings counts={genreCounts} selected={genreIds} onpick={toggleGenre} {size} {rows} />
{/snippet}

<section class={['explore', { full, busy: facets.loading }]} aria-label="Explore">
  {#if !all || !now}
    <p class="state">{facets.error ? 'The charts didn’t load. Change a filter to try again.' : ''}</p>
  {:else if !all.total}
    <p class="state">Your library's shape appears here after the first scan.</p>
  {:else if full}
    <div class="map">
      <div class="maphead">
        <h2>Song map</h2>
        <div class="seg" role="group" aria-label="Arrange the songs by">
          <button aria-pressed={mapBy === 'tempo'} onclick={() => arrange('tempo')}>Tempo and energy</button>
          <button aria-pressed={mapBy === 'sound'} onclick={() => arrange('sound')}>Sound</button>
        </div>
        <small>{mapBy === 'sound' ? 'Songs that sound alike sit together, colour is the genre they have or sound like.' : 'Tempo across, energy up, colour is the key.'} Click to play, drag to select.</small>
      </div>
      <div class="mapbox">
        <SongMap
          {query}
          {reload}
          by={mapBy}
          bind:heard
          {area}
          onarea={(a) => update({ sound_box: a?.join(',') ?? null })}
          {onopen}
          range={tempos.length ? [tempos[0].x - 0.5, tempos[tempos.length - 1].x + 0.5] : null}
          bpm={bpmRange(params)}
          energy={energyRange(params)}
          onselect={(b, e) => update({ ...bpmChange(b), ...energyChange(e) })}
        />
        {#if mapBy === 'sound' && heard === 0}
          <div class="invite">
            <AudioLines size={28} />
            <strong>Let Cratewise listen to your music</strong>
            <span>It then places songs that sound alike next to each other, whatever their tags say.</span>
            <a class="button primary" href={href('settings', { to: 'sound' })}>Set up sound models</a>
          </div>
        {/if}
      </div>
    </div>
    {#if feelAll.size}
      <div class="feel">
        <div><h2>Mood</h2><MoodBloom items={labelsOf('mood')} all={feelAll} now={feelNow} selected={feels} onpick={(id) => toggle('feel', String(id))} /></div>
        <div><h2>Time of day</h2><LabelFlow label="Time of day" height={212} items={labelsOf('time')} all={feelAll} now={feelNow} selected={feels} onpick={(id) => toggle('feel', String(id))} /></div>
        <div><h2>Set role</h2><LabelFlow label="Set role" height={212} items={labelsOf('role')} all={feelAll} now={feelNow} selected={feels} onpick={(id) => toggle('feel', String(id))} /></div>
      </div>
    {/if}
    <div class="tempo"><h2>Tempo <small>BPM</small>{#if missing}<small>{missing.toLocaleString()} without</small>{/if}</h2>{@render tempo(118)}</div>
    <div class="genres"><h2>Genres</h2>{@render genres(236, 9)}</div>
    <div class="keys"><h2>Keys</h2><div class="mid" bind:clientWidth={midW} bind:clientHeight={midH}>{@render wheel(Math.max(220, Math.min(midW, midH, 430)))}</div></div>
    <div class="more">
    <div class="years"><h2>Year released</h2>{@render year(104)}</div>
    <div class="energy"><h2>Energy</h2>{@render energy(104)}</div>
    <div class="sound">
      <h2>Sound</h2>
      <PickBars items={quality} selected={list('verdict')} onpick={(v) => toggle('verdict', v)} label="Sound quality" />
    </div>
    <div class="files">
      <h2>Files</h2>
      <PickBars items={formats} selected={list('format')} onpick={(v) => toggle('format', v)} label="Formats" />
    </div>
    </div>
  {:else}
    <div class="shape">
      <div><h2>Tempo <small>BPM</small></h2>{@render tempo(104)}</div>
      <div class="pair">
        <div><h2>Year</h2>{@render year(72)}</div>
        <div><h2>Energy</h2>{@render energy(72)}</div>
      </div>
    </div>
    <div class="keys"><h2>Keys</h2>{@render wheel(208)}</div>
    <div class="genres"><h2>Genres</h2>{@render genres(208, 7)}</div>
  {/if}
</section>

<style>
  .explore {
    display: grid;
    grid-template-columns: minmax(360px, 1fr) auto minmax(370px, 460px);
    gap: var(--s-8);
    padding: var(--s-5) var(--s-6);
    min-height: 254px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    transition: opacity var(--fast);
  }
  @media (max-width: 1400px) {
    .explore:not(.full) {
      grid-template-columns: minmax(300px, 1fr) auto minmax(330px, 400px);
      gap: var(--s-6);
    }
  }
  .explore > div,
  .shape > div,
  .pair > div {
    min-width: 0;
  }
  h2 {
    margin: 0 0 var(--s-3);
    font-size: var(--t-2);
    font-weight: 600;
    color: var(--muted);
  }
  small {
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--faint);
    margin-left: var(--s-3);
  }
  .shape {
    display: grid;
    gap: var(--s-4);
    align-content: start;
  }
  .pair {
    display: grid;
    grid-template-columns: 1.4fr 1fr;
    gap: var(--s-7);
  }
  .state {
    grid-column: 1 / -1;
    align-self: center;
    text-align: center;
    color: var(--muted);
  }
  .full {
    height: 100%;
    overflow: auto;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    grid-template-rows: minmax(300px, 1fr) auto auto;
    gap: var(--s-6) var(--s-8);
    background: var(--bg);
    border: 0;
    padding: var(--s-6) var(--s-7);
  }
  .map {
    grid-column: 1 / 9;
    display: flex;
    flex-direction: column;
  }
  .maphead {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-bottom: var(--s-3);
  }
  .maphead h2,
  .maphead small {
    margin: 0;
  }
  .invite {
    position: absolute;
    inset: 0;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: var(--s-4);
    text-align: center;
    color: var(--muted);
    background: var(--bg);
  }
  .invite strong {
    font-size: var(--t-4);
    color: var(--text);
  }
  .invite a {
    margin-top: var(--s-3);
  }
  .mapbox {
    position: relative;
    flex: 1;
    min-height: 0;
    border-radius: var(--radius-lg);
  }
  .full .keys {
    grid-column: 9 / 13;
    display: flex;
    flex-direction: column;
  }
  .mid {
    flex: 1;
    min-height: 0;
    display: grid;
    place-items: start center;
  }
  .full .tempo {
    grid-column: 1 / 9;
    grid-row: 2;
    padding: 0 var(--s-5) 0 var(--s-8);
  }
  .full .genres {
    grid-column: 9 / 13;
    grid-row: 2 / 4;
  }
  .more {
    grid-column: 1 / 9;
    display: grid;
    grid-template-columns: 2fr 1.3fr 1.2fr 1.1fr;
    gap: var(--s-8);
    padding: 0 var(--s-5) 0 var(--s-8);
  }
  .more > div {
    min-width: 0;
  }
  .feel {
    grid-column: 1 / 13;
    grid-row: 4;
    display: grid;
    grid-template-columns: 1fr 1.2fr 1.3fr;
    gap: var(--s-8);
    padding: var(--s-5) var(--s-5) var(--s-6) var(--s-8);
  }
  .feel > div {
    min-width: 0;
  }
  .full .keys {
    grid-row: 1;
  }
  @media (max-width: 1240px) {
    .explore:not(.full) {
      grid-template-columns: minmax(280px, 1fr) auto 236px;
      gap: var(--s-7);
    }
    .explore:not(.full) .genres :global(svg) {
      display: none;
    }
  }
</style>
