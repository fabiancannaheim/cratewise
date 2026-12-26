<script lang="ts">
  // The library at a glance: how healthy it is, what to do next, and its shape. The charts
  // are the Library's own; clicking one opens the Library with that filter.
  import { ArrowRight, ChartColumn, Copy, Gauge, ShieldAlert, Table2, Tags, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import Filled from '../components/Filled.svelte'
  import GenreRings from '../components/charts/GenreRings.svelte'
  import GrowthChart from '../components/charts/GrowthChart.svelte'
  import PickBars from '../components/charts/PickBars.svelte'
  import RangeBars from '../components/charts/RangeBars.svelte'
  import RankedBars from '../components/charts/RankedBars.svelte'
  import KeyWheel from '../components/KeyWheel.svelte'
  import Skeleton from '../components/Skeleton.svelte'
  import { api, errorText, type Insights, type Stats } from '../lib/api'
  import { FORMAT_ORDER, formatColor, pct, QUALITY_COLOR, QUALITY_ORDER } from '../lib/charts'
  import { bins, bpmChange, byValue, energyChange, energyText, facets, loadFacets, yearChange } from '../lib/facets.svelte'
  import { bytes, longDuration, VERDICTS } from '../lib/format'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { showKey } from '../lib/keys'
  import { href, navigate } from '../lib/router.svelte'

  let s = $state<Stats | null>(null)
  let ins = $state<Insights | null>(null)
  let error = $state<string | null>(null)

  async function load() {
    error = null
    try {
      const [a, b] = await Promise.all([api.get<Stats>('/api/stats'), api.get<Insights>('/api/stats/insights'), loadFacets('', true), loadGenres()])
      s = a
      ins = b
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    load()
    return whenJobFinishes(load)
  })

  const total = $derived(s?.totals.tracks ?? 0)
  const score = $derived(ins && ins.health.tracks ? Math.round((100 * ins.health.clean) / ins.health.tracks) : 0)
  const f = $derived(facets.all)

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
        action: 'Review',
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
    return all.filter((x) => x.n > 0)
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
      { title: 'How it grew', head: 'Month, tracks so far', rows: ins.added_by_month.map((m): [string, number] => [m.value, (sum += m.n)]) },
      { title: 'Sound quality', head: 'Quality', rows: quality.map((q): [string, number] => [q.label, q.all]) },
      { title: 'Formats', head: 'Format', rows: formats.map((q): [string, number] => [q.label, q.all]) },
      { title: 'Labels', head: 'Label', rows: rows(ins.labels) },
    ]
  })
  const energies = Array.from({ length: 5 }, (_, i) => `var(--energy-${i + 1})`)
</script>

<div class="page">
  {#if error}
    <h1>Overview</h1>
    <p class="error" role="alert">The numbers didn't load: {error}</p>
    <button onclick={load}>Try again</button>
  {:else if !s || !ins || !f}
    <h1>Overview</h1>
    <Skeleton height="190px" radius="var(--radius-lg)" />
    <div class="gap"></div>
    <Skeleton height="220px" radius="var(--radius-lg)" />
  {:else}
    <section class="top">
      <div class="score">
        <h1>
          <span class="n">{score} %</span> of your library is in good shape
        </h1>
        <div class="meter" role="img" aria-label="{score} % in good shape"><i style:width="{score}%"></i></div>
        <p>
          {ins.health.clean.toLocaleString()} of {ins.health.tracks.toLocaleString()} tracks are analyzed, sound as good
          as their format, have an artist and a title, and are no extra copy.
        </p>
        <dl>
          <div><dd>{total.toLocaleString()}</dd><dt>tracks</dt></div>
          <div><dd>{longDuration(s.totals.duration_s)}</dd><dt>of music</dt></div>
          <div><dd>{bytes(s.totals.size_bytes)}</dd><dt>on disk</dt></div>
          <div><dd>{pct(s.totals.lossless, total)}</dd><dt>lossless</dt></div>
        </dl>
      </div>
      <div class="next">
        <h2>What to do next</h2>
        {#each steps as st (st.text)}
          <button onclick={st.go}>
            <span class="tone-{st.tone}"><st.icon size={17} /></span>
            <span class="what"><strong>{st.text}</strong><span>{st.detail}</span></span>
            <span class="go">{st.action} <ArrowRight size={14} /></span>
          </button>
        {:else}<p>Nothing. Your library is in great shape.</p>{/each}
      </div>
    </section>

    <Filled />

    <section class="shape">
      <header>
        <h2>The shape of your library</h2>
        <p>Every chart opens the tracks behind it. <a href={href('library')} onclick={() => localStorage.setItem('cratewise.library-view', 'explore')}>Explore them all together</a></p>
        <button class="numbers" aria-pressed={numbers} onclick={() => (numbers = !numbers)}>{#if numbers}<ChartColumn size={14} /> Show charts{:else}<Table2 size={14} /> Show numbers{/if}</button>
      </header>
      {#if numbers}
        {#each tables as t (t.title)}
          <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
          <div class="table" role="region" aria-label={t.title} tabindex="0">
            <h3>{t.title}</h3>
            <table class="plain">
              <thead><tr><th>{t.head}</th><th class="num">Tracks</th></tr></thead>
              <tbody>{#each t.rows as [name, n] (name)}<tr><td>{name}</td><td class="num">{n.toLocaleString()}</td></tr>{/each}</tbody>
            </table>
          </div>
        {/each}
      {:else}
      <div class="tempo">
        <h3>Tempo, BPM</h3>
        <RangeBars data={bins(f.bpm, f.bpm)} onselect={(r) => open(bpmChange(r))} label="Tempo" name={(x) => `${x} BPM`} color={() => 'var(--wave-low)'} mirror height={150} />
      </div>
      <div class="keys">
        <h3>Keys</h3>
        <KeyWheel counts={byValue(f.key)} size={296} onpick={(key) => open({ key })} />
      </div>
      <div class="energy">
        <h3>Energy</h3>
        <RangeBars data={bins(f.energy, f.energy, 0, 9)} onselect={(r) => open(energyChange(r))} label="Energy" name={(x) => `energy ${energyText([x, x])}`} color={(x) => energies[Math.floor(x / 2)]} every={3} ticks={(x) => (x === 0 ? 'calm' : x === 9 ? 'intense' : '')} height={104} />
      </div>
      <div class="years">
        <h3>Year released</h3>
        {#if f.year.length}
          <RangeBars data={bins(f.year, f.year)} onselect={(r) => open(yearChange(r))} label="Year released" color={() => 'var(--wave-mid)'} height={104} every={f.year.length > 40 ? 10 : 5} />
        {:else}<p>No year tags.</p>{/if}
      </div>
      <div class="genres">
        <h3>Genres <a href={href('genres')}>Genre map</a></h3>
        <GenreRings counts={new Map(f.genre.map((g) => [g.value, g.n]))} onpick={(id) => open({ genre: String(id) })} size={196} rows={6} />
      </div>
      {#if ins.added_by_month.length > 1}
        <div class="growth">
          <h3>How it grew</h3>
          <GrowthChart data={ins.added_by_month} height={190} />
        </div>
      {/if}
      <div class="sound">
        <h3>Sound quality</h3>
        <PickBars items={quality} onpick={(verdict) => open({ verdict })} label="Sound quality" />
      </div>
      <div class="files">
        <h3>Formats</h3>
        <PickBars items={formats} onpick={(format) => open({ format })} label="Formats" />
      </div>
      <div class="labels">
        <h3>Labels you have most of</h3>
        {#if ins.labels.length}<RankedBars data={ins.labels.slice(0, 7)} {total} link={(label) => href('library', { label })} />{:else}<p>No label tags.</p>{/if}
      </div>
      {/if}
    </section>
  {/if}
</div>

<style>
  p {
    margin: 0;
    color: var(--muted);
  }
  .gap {
    height: var(--s-7);
  }
  .top {
    display: grid;
    grid-template-columns: 1.1fr 1fr;
    gap: var(--s-9);
    padding-bottom: var(--s-6);
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
    font-weight: 600;
  }
  .n {
    display: block;
    font-size: var(--t-8);
    font-weight: 700;
    letter-spacing: -0.015em;
  }
  .meter {
    height: 10px;
    margin: var(--s-5) 0;
    border-radius: var(--radius-sm);
    background: var(--chart-rest);
  }
  .meter i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--ok-fill);
  }
  dl {
    display: flex;
    gap: var(--s-8);
    margin: var(--s-6) 0 0;
  }
  dl div {
    display: flex;
    flex-direction: column;
  }
  dd {
    margin: 0;
    font-size: var(--t-6);
    font-weight: 600;
  }
  dt {
    color: var(--faint);
  }
  h2 {
    margin: 0 0 var(--s-3);
  }
  .next button {
    width: 100%;
    min-height: 36px;
    padding: 0 var(--s-4);
    margin-left: calc(var(--s-4) * -1);
    gap: var(--s-5);
    background: none;
    font-weight: 400;
  }
  .next button:hover {
    background: var(--surface-2);
  }
  .what {
    flex: 1;
    display: flex;
    gap: var(--s-4);
    text-align: left;
  }
  .what span,
  .go {
    color: var(--muted);
  }
  .what strong {
    font-weight: 600;
  }
  .next button > span {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  .shape {
    display: grid;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: var(--s-7) var(--s-8);
    padding-top: var(--s-6);
    border-top: 1px solid var(--border);
  }
  .shape header {
    grid-column: 1 / -1;
    display: flex;
    align-items: baseline;
    gap: var(--s-6);
  }
  .numbers {
    margin-left: auto;
  }
  .table {
    grid-column: span 3;
    max-height: 320px;
    overflow: auto;
  }
  .num {
    text-align: right;
  }
  .shape header h2 {
    margin: 0;
    font-size: var(--t-6);
  }
  h3 {
    margin: 0 0 var(--s-4);
    color: var(--muted);
    display: flex;
    gap: var(--s-5);
  }
  h3 a {
    font-weight: 400;
    font-size: var(--t-3);
  }
  .tempo {
    grid-column: 1 / 9;
  }
  .keys {
    grid-column: 9 / 13;
    grid-row: 2 / 4;
  }
  .energy {
    grid-column: 1 / 4;
  }
  .years {
    grid-column: 4 / 9;
  }
  .genres {
    grid-column: 1 / 9;
  }
  .genres:not(:has(+ .growth)) {
    grid-column: 1 / -1;
  }
  .growth {
    grid-column: 9 / 13;
  }
  .sound,
  .files {
    grid-column: span 4;
  }
  .labels {
    grid-column: span 4;
  }
</style>
