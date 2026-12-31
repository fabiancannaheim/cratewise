<script lang="ts">
  // The library at a glance: how healthy it is, what to do next, and its shape. The charts
  // are the Library's own; clicking one opens the Library with that filter.
  import { ArrowRight, ChartColumn, ChartNetwork, Copy, Gauge, ListChecks, Package, Share2, ShieldAlert, Table2, Tags, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { cubicOut } from 'svelte/easing'
  import { prefersReducedMotion, Tween } from 'svelte/motion'
  import Filled from '../components/Filled.svelte'
  import GenreRings from '../components/charts/GenreRings.svelte'
  import GrowthChart from '../components/charts/GrowthChart.svelte'
  import LabelFlow from '../components/charts/LabelFlow.svelte'
  import MoodBloom from '../components/charts/MoodBloom.svelte'
  import PickBars from '../components/charts/PickBars.svelte'
  import RangeBars from '../components/charts/RangeBars.svelte'
  import RankedBars from '../components/charts/RankedBars.svelte'
  import Space from '../components/charts/Space.svelte'
  import TempoByGenre from '../components/charts/TempoByGenre.svelte'
  import Artwork from '../components/Artwork.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import KeyWheel from '../components/KeyWheel.svelte'
  import SharePicture from '../components/SharePicture.svelte'
  import Skeleton from '../components/Skeleton.svelte'
  import { api, errorText, type Insights, type Stats, type Track, type TrackPage } from '../lib/api'
  import { FORMAT_ORDER, formatColor, pct, QUALITY_COLOR, QUALITY_ORDER } from '../lib/charts'
  import { bins, bpmChange, byValue, energyChange, energyText, facets, loadFacets, yearChange } from '../lib/facets.svelte'
  import { bytes, longDuration, VERDICTS } from '../lib/format'
  import { familyOf, familySlots, genreState, loadGenres, seriesColor, slotOf } from '../lib/genres.svelte'
  import { inview } from '../lib/inview'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { showKey } from '../lib/keys'
  import { labelState, loadLabels } from '../lib/labels.svelte'
  import { fromList, play, player } from '../lib/player.svelte'
  import { guide, loadSources, sources, stepDone, STEPS } from '../lib/sources.svelte'
  import { href, navigate, replaceParams, route } from '../lib/router.svelte'

  let s = $state<Stats | null>(null)
  let ins = $state<Insights | null>(null)
  let error = $state<string | null>(null)
  let fresh = $state<Track[]>([])

  async function load() {
    error = null
    try {
      const [a, b] = await Promise.all([api.get<Stats>('/api/stats'), api.get<Insights>('/api/stats/insights'), loadFacets('', true), loadGenres(), loadLabels()])
      s = a
      ins = b
      void loadSources()
      fresh = (await api.get<TrackPage>('/api/tracks?sort=added&desc=true&limit=16')).items
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    load()
    return whenJobFinishes(() => (reload++, load()))
  })

  const total = $derived(s?.totals.tracks ?? 0)
  const score = $derived(ins && ins.health.tracks ? Math.round((100 * ins.health.clean) / ins.health.tracks) : 0)
  const f = $derived(facets.all)
  const feel = $derived(new Map((f?.feel ?? []).map((d) => [d.value, d.n])))
  const labelsOf = (key: string) => labelState.lists.find((l) => l.key === key)?.labels ?? []

  /** Open the Library with these filters. */
  function open(changes: Record<string, string | null>) {
    navigate('library', Object.fromEntries(Object.entries(changes).filter((x): x is [string, string] => x[1] !== null)))
  }

  type Step = { n: number; text: string; detail: string; action: string; icon: typeof Copy; tone: string; go: () => void }
  const steps = $derived.by((): Step[] => {
    if (!s || !ins) return []
    const p = s.problems
    const all: Step[] = [
      {
        n: p.duplicate_groups,
        text: `${p.duplicate_groups.toLocaleString()} songs you have more than once`,
        detail: p.reclaimable_bytes ? `${bytes(p.reclaimable_bytes)} to free` : 'extra copies',
        action: 'Clean up',
        icon: Copy,
        tone: 'warn',
        go: () => navigate('duplicates'),
      },
      {
        n: p.fake_lossless,
        text: `${p.fake_lossless.toLocaleString()} fake lossless`,
        detail: 'made from an MP3, not as good as they claim',
        action: 'Look',
        icon: ShieldAlert,
        tone: 'bad',
        go: () => navigate('library', { verdict: 'fake_lossless' }),
      },
      {
        n: ins.health.not_analyzed,
        text: `${ins.health.not_analyzed.toLocaleString()} not analyzed yet`,
        detail: 'no BPM, key or quality check',
        action: 'Show',
        icon: Gauge,
        tone: 'info',
        go: () => navigate('library', { not_analyzed: 'true' }),
      },
      {
        n: p.suspicious,
        text: `${p.suspicious.toLocaleString()} suspicious quality`,
        detail: 'lossless, but cut off like an MP3',
        action: 'Look',
        icon: TriangleAlert,
        tone: 'warn',
        go: () => navigate('library', { verdict: 'suspicious' }),
      },
      {
        n: p.low_bitrate,
        text: `${p.low_bitrate.toLocaleString()} below club quality`,
        detail: 'worth a better copy',
        action: 'Show',
        icon: TriangleAlert,
        tone: 'warn',
        go: () => navigate('library', { verdict: 'low_bitrate' }),
      },
      {
        n: p.missing_tags,
        text: `${p.missing_tags.toLocaleString()} without artist or title`,
        detail: 'hard to find on the CDJs',
        action: 'Fix',
        icon: Tags,
        tone: 'muted',
        go: () => navigate('issues'),
      },
    ]
    // First the way to one's own genres: everything else gets better with it.
    const b = sources.bags
    const start: Step[] = [
      { n: guide.at === 'on' && !!b && !STEPS.every(stepDone) ? 1 : 0, text: 'Finish setting up', detail: `${STEPS.filter(stepDone).length} of ${STEPS.length} steps done`, action: 'Go on', icon: ListChecks, tone: 'info', go: () => navigate('setup') },
      { n: guide.at !== 'on' && b && !b.bags && b.songs - b.none >= 50 ? 1 : 0, text: 'Pack your music into bags', detail: 'your own top-level genres, about ten minutes', action: 'Pack', icon: Package, tone: 'info', go: () => navigate('bags') },
    ]
    const m = sources.measured
    const rest = m ? m.songs - m.done : 0
    if (rest) all.push({ n: rest, text: `${rest.toLocaleString()} without groove, bass and structure`, detail: 'not measured yet, so the maps leave them out', action: 'Measure', icon: Gauge, tone: 'info', go: () => navigate('info') })
    return [...start, ...all].filter((x) => x.n > 0)
  })

  const formats = $derived.by(() => {
    const n = byValue(f?.format)
    const known = FORMAT_ORDER.filter((x) => n[x])
    return [...known, ...Object.keys(n).filter((x) => !known.includes(x))].map((x) => ({
      value: x, label: x.toUpperCase(), all: n[x], now: n[x], color: formatColor(x),
    }))
  })
  const quality = $derived.by(() => {
    const n = byValue(f?.quality)
    return QUALITY_ORDER.filter((q) => n[q]).map((q) => ({ value: q, label: VERDICTS[q]?.label ?? q, all: n[q], now: n[q], color: QUALITY_COLOR[q] }))
  })
  /** The same charts as plain rows. */
  let numbers = $state(false)
  const tables = $derived.by(() => {
    if (!f || !ins) return []
    const rows = (x: { value: string | number; n: number }[], name: (v: string | number) => string = String): [string, number][] => x.map((d) => [name(d.value), d.n])
    let sum = 0
    return [
      { title: 'Tempo', head: 'BPM', rows: rows(f.bpm) },
      { title: 'Keys', head: 'Key', rows: rows(f.key, (k) => showKey(String(k))) },
      { title: 'Energy', head: 'Energy', rows: rows(f.energy, (x) => energyText([Number(x), Number(x)])) },
      { title: 'Year released', head: 'Year', rows: rows(f.year) },
      { title: 'Genres', head: 'Genre', rows: f.genre.map((g): [string, number] => [genreState.byId.get(Number(g.value))?.name ?? String(g.value), g.n]) },
      { title: 'How it grew', head: 'Month, songs so far', rows: ins.added_by_month.map((m): [string, number] => [m.value, (sum += m.n)]) },
      { title: 'Sound quality', head: 'Quality', rows: quality.map((q): [string, number] => [q.label, q.all]) },
      { title: 'Formats', head: 'Format', rows: formats.map((q): [string, number] => [q.label, q.all]) },
      { title: 'Labels', head: 'Label', rows: rows(ins.labels) },
    ]
  })
  // ---- the genre families, and the one the pointer is on in any chart
  const slots = $derived(genreState.tree ? familySlots(genreState.tree, genreState.byId) : new Map<number, number>())
  const familyId = (genre: number) => familyOf(genre, slots, genreState.byId)?.id
  const families = $derived.by(() => {
    const n = new Map<number, number>()
    for (const [genre, , , k] of ins?.tempo ?? []) {
      const id = familyId(genre)
      if (id !== undefined) n.set(id, (n.get(id) ?? 0) + k)
    }
    return [...n]
      .map(([id, k]) => ({ id, n: k, name: genreState.byId.get(id)?.name ?? '', color: seriesColor(slots.get(id) ?? 8) }))
      .sort((a, b) => b.n - a.n || a.name.localeCompare(b.name))
      .slice(0, 8)
  })
  let focus = $state<number | null>(null)
  const focusColor = $derived(focus === null ? null : seriesColor(slots.get(focus) ?? 8))
  const tempoByGenre = $derived((ins?.tempo ?? []).map(([genre, bpm, , n]): [number, number, number] => [genre, bpm, n]))
  /** Years by genre family, in the colours of the genre rings. */
  const byFamily = $derived.by(() => {
    const out = new Map<number, { n: number; color: string }[]>()
    if (!genreState.tree) return out
    for (const [genre, year, n] of ins?.year_genre ?? []) {
      const slot = genre ? slotOf(genre, slots, genreState.byId) : 8
      const color = slot < 0 ? 'var(--series-other)' : seriesColor(slot)
      const list = out.get(year) ?? []
      const same = list.find((x) => x.color === color)
      if (same) same.n += n
      else list.push({ n, color })
      out.set(year, list)
    }
    for (const list of out.values()) list.sort((a, b) => a.color.localeCompare(b.color))
    return out
  })
  const partsOfYear = (x: number) =>
    (byFamily.get(x) ?? []).map((p) => (focusColor && p.color !== focusColor ? { ...p, color: 'var(--chart-rest)' } : p))

  // ---- numbers that count up once
  const counted = new Tween(0, { easing: cubicOut })
  $effect(() => {
    if (s) void counted.set(1, { duration: prefersReducedMotion.current ? 0 : 1100 })
  })
  const up = (n: number) => Math.round(n * counted.current)

  let family = $state<number | null>(null) // the genre family that shapes the landscape
  let reload = $state(0)
  let screen = $state(900)
  // Also from the command palette: #/overview?share=1
  const sharing = $derived(route.page === 'overview' && route.params.has('share'))
  const share = (on: boolean) => replaceParams(new URLSearchParams(on ? { share: '1' } : {}))
  let wheelSeen = $state(prefersReducedMotion.current)
  function wheel(node: HTMLElement) {
    const eye = new IntersectionObserver(([e]) => (wheelSeen ||= e.isIntersecting))
    eye.observe(node)
    return () => eye.disconnect()
  }
  /** A cover leans towards the pointer, and the light on it follows. */
  function lean(e: PointerEvent) {
    const el = e.currentTarget as HTMLElement
    const r = el.getBoundingClientRect()
    el.style.setProperty('--x', ((e.clientX - r.left) / r.width).toFixed(3))
    el.style.setProperty('--y', ((e.clientY - r.top) / r.height).toFixed(3))
  }
  const energies = Array.from({ length: 5 }, (_, i) => `var(--energy-${i + 1})`)
</script>

<svelte:window bind:innerHeight={screen} />

{#if sharing && s && ins}
  <SharePicture families={families.map((x) => ({ id: x.id, name: x.name, color: slots.get(x.id) ?? 8 }))} onclose={() => share(false)} />
{/if}

<div class="page">
  {#if error}
    <h1>Overview</h1>
    <p class="error" role="alert">The numbers didn't load: {error}</p>
    <button onclick={load}>Try again</button>
  {:else if !s || !ins || !f}
    <h1>Overview</h1>
    <div class="wait" aria-busy="true"><Skeleton height="220px" radius="var(--radius-lg)" /><Skeleton height="240px" radius="var(--radius-lg)" /></div>
  {:else}
    {@const land = !numbers && ins.tempo.length > 0}
    <div class={{ hero: land }}>
    <header class="top">
      <div>
        <h1>Your library</h1>
        <p class="facts">
          <span><b><span class="sr-only">{total.toLocaleString()}</span><span aria-hidden="true">{up(total).toLocaleString()}</span></b> songs</span>
          <span><b>{longDuration(s.totals.duration_s)}</b> of music</span>
          <span><b>{bytes(s.totals.size_bytes)}</b> on disk</span>
          <span><b>{pct(s.totals.lossless, total)}</b> lossless</span>
        </p>
      </div>
      <div class="acts">
        <a class="button" href={href('anatomy', family === null ? {} : { genre: family })}><ChartNetwork size={16} /> Anatomy</a>
        <button onclick={() => share(true)}><Share2 size={16} /> Share</button>
        <button aria-pressed={numbers} onclick={() => (numbers = !numbers)}>{#if numbers}<ChartColumn size={16} /> Show charts{:else}<Table2 size={16} /> Show numbers{/if}</button>
      </div>
    </header>
    {#if land}
      <Space
        store="overview"
        query={family === null ? '' : `genre=${family}`}
        params={new URLSearchParams()}
        {reload}
        top={118}
        tint={families.find((x) => x.id === family)?.color ?? null}
        height={Math.round(Math.max(400, Math.min(640, screen * 0.62)))}
        onopen={(c) => open({ ...c, genre: family === null ? null : String(family) })}
        onsong={(id) => open({ track: String(id) })}
      />
      <div class="picks" role="group" aria-label="Which music">
        <button aria-pressed={family === null} onclick={() => (family = null)}>All</button>
        {#each families as f (f.id)}
          <button aria-pressed={family === f.id} onclick={() => (family = family === f.id ? null : f.id)} style:--c={f.color}><i></i>{f.name} <span class="num">{f.n.toLocaleString()}</span></button>
        {/each}
      </div>
    {/if}
    </div>

    <section class="health" {@attach inview}>
      <div class="shape">
        <svg viewBox="0 0 128 128" width="172" height="172" role="img" aria-label="{score} % in good shape">
          {#each { length: 100 } as _, i (i)}
            <g transform="rotate({i * 3.6} 64 64)"><line x1="64" x2="64" y1="3" y2="15" />{#if i < score}<line class="lit in-up" style:--i={i * 0.9} style:--p="{i}%" x1="64" x2="64" y1="3" y2="15" />{/if}</g>
          {/each}
          <text x="64" y="66" dy="0.32em">{up(score)} %</text>
        </svg>
        <div>
          <h2>in good shape</h2>
          <p>{ins.health.clean.toLocaleString()} of {ins.health.tracks.toLocaleString()} songs are analyzed, sound as good as their format, have an artist and a title, and are no extra copy.</p>
        </div>
      </div>
      <div class="next">
        <h2>{steps.length ? 'What to do next' : 'Nothing to do'}</h2>
        {#each steps as st, i (st.text)}
          <button class={{ first: !i }} onclick={st.go}>
            <span class="tone-{st.tone}"><st.icon size={20} /></span>
            <span class="what"><strong>{st.text}</strong><span>{st.detail}</span></span>
            <span class="go">{st.action} <ArrowRight size={16} /></span>
          </button>
        {:else}<p>Your library is in great shape.</p>{/each}
      </div>
    </section>

    {#if fresh.length}
      <section {@attach inview}>
        <div class="line"><h2>Latest in your library</h2><a href={href('library', { sort: 'added', desc: 'true' })}>Show all, newest first</a></div>
        <ul class="covers">
          {#each fresh as t, i (t.id)}
            {@const on = player.track?.id === t.id && player.playing}
            <li class="in-fade" style:--i={i * 4}>
              <button class={{ on }} onpointermove={lean} aria-label="{on ? 'Pause' : 'Listen to'} {t.title ?? t.filename}" onclick={() => play(t, { list: fromList(fresh) })}>
                <Artwork trackId={t.id} size="fill" seed={t.artist} radius="var(--radius)" /><span class="shine"></span><span class="disc"><PlayIcon playing={on} size={20} /></span>
              </button>
              <a class="clip" href={href('library', { track: t.id })} title={t.title ?? t.filename}>{t.title ?? t.filename}</a>
              <span class="clip">{t.artist ?? 'Unknown artist'}</span>
            </li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if numbers}
      <section class="tables">
        {#each tables as t (t.title)}
          <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
          <div class="table" role="region" aria-label={t.title} tabindex="0">
            <h2>{t.title}</h2>
            <table class="plain">
              <thead><tr><th>{t.head}</th><th class="num">Songs</th></tr></thead>
              <tbody>{#each t.rows as [name, n] (name)}<tr><td>{name}</td><td class="num">{n.toLocaleString()}</td></tr>{/each}</tbody>
            </table>
          </div>
        {/each}
      </section>
    {:else}
      <section class="two" {@attach inview}>
        <div>
          <div class="line"><h2>Genres</h2><a href={href('genres')}>Genre map</a></div>
          <GenreRings counts={new Map(f.genre.map((g) => [g.value, g.n]))} onpick={(id) => open({ genre: String(id) })} size={300} rows={8} {focus} onfocus={(id) => (focus = id)} />
        </div>
        <div>
          <div class="line"><h2>Where each genre sits in tempo</h2></div>
          <TempoByGenre data={tempoByGenre} {focus} onfocus={(id) => (focus = id)} />
        </div>
      </section>
      {#if feel.size}
        <section class="feel" {@attach inview}>
          <div><h2>Mood</h2><MoodBloom items={labelsOf('mood')} all={feel} now={feel} selected={[]} onpick={(id) => open({ feel: String(id) })} /></div>
          <div><h2>Time of day</h2><LabelFlow label="Time of day" height={212} items={labelsOf('time')} all={feel} now={feel} selected={[]} onpick={(id) => open({ feel: String(id) })} /></div>
          <div><h2>Set role</h2><LabelFlow label="Set role" height={212} items={labelsOf('role')} all={feel} now={feel} selected={[]} onpick={(id) => open({ feel: String(id) })} /></div>
        </section>
      {/if}
      <section class="two keys" {@attach inview}>
        <div>
          <h2>Keys</h2>
          <div class="wheel" {@attach wheel}><KeyWheel counts={byValue(f.key)} grown={wheelSeen} size={340} onpick={(key) => open({ key })} /></div>
        </div>
        <div class="stack">
          <div>
            <div class="line"><h2>Year released</h2><p>in the colours of the genres</p></div>
            {#if f.year.length}
              <RangeBars data={bins(f.year, f.year)} onselect={(r) => open(yearChange(r))} label="Year released" color={() => 'var(--series-other)'} parts={partsOfYear} height={150} every={f.year.length > 40 ? 10 : 5} />
            {:else}<p>No year tags.</p>{/if}
          </div>
          <div>
            <h2>Energy</h2>
            <RangeBars data={bins(f.energy, f.energy, 0, 9)} onselect={(r) => open(energyChange(r))} label="Energy" name={(x) => `energy ${energyText([x, x])}`} color={(x) => energies[Math.floor(x / 2)]} leds thick={120} every={3} ticks={(x) => (x === 0 ? 'calm' : x === 9 ? 'intense' : '')} height={138} />
          </div>
        </div>
      </section>
      <section class="three" {@attach inview}>
        <div>
          <h2>Sound quality</h2>
          <PickBars items={quality} onpick={(verdict) => open({ verdict })} label="Sound quality" />
        </div>
        <div>
          <h2>Formats</h2>
          <PickBars items={formats} onpick={(format) => open({ format })} label="Formats" />
        </div>
        <div>
          <h2>Labels you have most of</h2>
          {#if ins.labels.length}<RankedBars data={ins.labels.slice(0, 7)} {total} link={(label) => href('library', { label })} />{:else}<p>No label tags.</p>{/if}
        </div>
      </section>
      {#if ins.added_by_month.length > 1}
        <section {@attach inview}>
          <h2>How it grew</h2>
          <GrowthChart data={ins.added_by_month} height={240} />
        </section>
      {/if}
    {/if}

    <Filled />
  {/if}
</div>

<style>
  .page {
    display: flex;
    flex-direction: column;
    gap: var(--s-9);
  }
  .page > :global(*) {
    flex: none;
    min-width: 0;
  }
  p {
    margin: 0;
    color: var(--muted);
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
  }
  h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-4);
  }
  .wait {
    display: grid;
    gap: var(--s-7);
  }
  .top {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--s-6);
  }
  .top b {
    font-weight: 600;
    color: var(--text);
  }
  .line {
    display: flex;
    align-items: baseline;
    gap: var(--s-6);
    margin-bottom: var(--s-5);
  }
  .line h2 {
    margin: 0;
  }
  .facts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2) var(--s-7);
    margin-top: var(--s-4);
  }
  .facts b {
    font-size: var(--t-4);
    font-variant-numeric: tabular-nums;
  }
  /* The landscape goes from edge to edge; the title stands in its sky. */
  .hero {
    position: relative;
    margin: calc(var(--s-7) * -1) calc(var(--s-8) * -1) 0;
  }
  .hero .top {
    position: absolute;
    z-index: 1;
    inset: 0 0 auto;
    align-items: flex-start;
    padding: var(--s-7) var(--s-8) 0;
    pointer-events: none;
  }
  .acts {
    display: flex;
    gap: var(--s-4);
  }
  .hero .top :is(button, a) {
    pointer-events: auto;
  }
  .picks {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    padding: var(--s-5) var(--s-8) 0;
  }
  .picks button {
    background: none;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-full);
    font-weight: 500;
  }
  .picks button:hover {
    background: var(--surface-2);
  }
  .picks button[aria-pressed='true'] {
    border-color: var(--text);
    background: var(--surface-3);
  }
  .picks i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--c);
  }
  .picks .num {
    color: var(--muted);
    font-weight: 400;
  }
  .feel {
    display: grid;
    grid-template-columns: 1fr 1.2fr 1.3fr;
    gap: var(--s-8);
  }
  .health {
    display: grid;
    grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
    align-items: center;
    gap: var(--s-9);
  }
  .shape {
    display: flex;
    align-items: center;
    gap: var(--s-7);
  }
  .shape svg {
    flex: none;
  }
  .shape h2 {
    margin-bottom: var(--s-3);
    font-size: var(--t-5);
  }
  line {
    stroke: var(--chart-rest);
    stroke-width: 2;
    stroke-linecap: round;
  }
  line.lit {
    stroke: color-mix(in oklab, var(--ok-fill) var(--p), var(--energy-1));
  }
  text {
    fill: var(--text);
    font-size: var(--t-5);
    font-weight: 700;
    text-anchor: middle;
  }
  .next button {
    display: flex;
    width: 100%;
    min-height: var(--control-l);
    padding: 0 var(--s-5);
    margin-left: calc(var(--s-5) * -1);
    gap: var(--s-5);
    background: none;
    font-weight: 400;
  }
  .next button:hover {
    background: var(--surface-2);
  }
  .next button > span {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  .next .what {
    flex: 1;
    min-width: 0;
    gap: var(--s-4);
    text-align: left;
  }
  .what strong {
    font-weight: 600;
    white-space: nowrap;
  }
  .what span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .what span,
  .go {
    color: var(--muted);
  }
  .next .first .go {
    min-height: var(--control);
    padding: 0 var(--s-5);
    border-radius: var(--radius);
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 600;
  }
  .covers {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(124px, 1fr));
    grid-template-rows: auto;
    grid-auto-rows: 0;
    gap: 0 var(--s-6);
    overflow: hidden;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .covers li {
    display: grid;
    align-content: start;
    min-width: 0;
    overflow: hidden;
    padding: var(--s-2);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .covers button {
    position: relative;
    padding: 0;
    margin-bottom: var(--s-3);
    background: none;
    border-radius: var(--radius);
  }
  @media (prefers-reduced-motion: no-preference) {
    .covers button {
      transition: transform var(--slow) var(--ease);
    }
    .covers button:hover {
      transform: perspective(420px) rotateX(calc((0.5 - var(--y, 0.5)) * 16deg)) rotateY(calc((var(--x, 0.5) - 0.5) * 16deg)) scale(1.03);
    }
  }
  .shine {
    position: absolute;
    inset: 0;
    border-radius: var(--radius);
    background: radial-gradient(circle at calc(var(--x, 0.5) * 100%) calc(var(--y, 0.5) * 100%), color-mix(in oklab, white 34%, transparent), transparent 60%);
    opacity: 0;
    transition: opacity var(--slow) var(--ease);
  }
  .covers button:hover .shine {
    opacity: 1;
  }
  .covers a {
    color: var(--text);
    font-weight: 600;
    text-decoration: none;
  }
  .covers a:hover {
    text-decoration: underline;
  }
  .disc {
    position: absolute;
    left: 8px;
    bottom: 8px;
    display: grid;
    place-items: center;
    width: 40px;
    height: 40px;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
    transition: opacity var(--fast) var(--ease);
  }
  .covers button:hover .disc,
  .covers button:focus-visible .disc,
  .on .disc {
    opacity: 0.92;
  }
  .two {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: var(--s-9);
  }
  .keys {
    grid-template-columns: 340px minmax(0, 1fr);
  }
  .wheel {
    display: flex;
  }
  .stack {
    display: grid;
    align-content: space-between;
    gap: var(--s-7);
  }
  .three {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s-9);
  }
  .tables {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
    gap: var(--s-7) var(--s-8);
  }
  .table {
    max-height: 320px;
    overflow: auto;
  }
  .num {
    text-align: right;
  }
  @media (max-width: 1240px) {
    .two:not(.keys) {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
