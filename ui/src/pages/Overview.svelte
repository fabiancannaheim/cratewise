<script lang="ts">
  // The library at a glance (docs/UI_PLAN.md 4.5, D-028): how healthy it is and what to
  // do next, then the shape of the collection. Every chart answers hover and has a table.
  import PageHeader from '../components/PageHeader.svelte'
  import Skeleton from '../components/Skeleton.svelte'
  import KeyWheel from '../components/KeyWheel.svelte'
  import ChartCard from '../components/charts/ChartCard.svelte'
  import Histogram from '../components/charts/Histogram.svelte'
  import StackedBar from '../components/charts/StackedBar.svelte'
  import GrowthChart from '../components/charts/GrowthChart.svelte'
  import RankedBars from '../components/charts/RankedBars.svelte'
  import { onMount } from 'svelte'
  import { ArrowRight, Copy, FileQuestion, Gauge, ShieldAlert, Tags, TriangleAlert } from '@lucide/svelte'
  import { api, errorText, type Insights, type Stats } from '../lib/api'
  import { bytes, longDuration, VERDICTS } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { contiguous, FORMAT_ORDER, formatColor, pct, QUALITY_COLOR, QUALITY_ORDER } from '../lib/charts'

  let s = $state<Stats | null>(null)
  let ins = $state<Insights | null>(null)
  let error = $state<string | null>(null)
  let topGenres = $state<{ id: number; name: string; n: number }[]>([])

  async function load() {
    try {
      const [a, b, g] = await Promise.all([
        api.get<Stats>('/api/stats'),
        api.get<Insights>('/api/stats/insights'),
        api.get<{ id: number; name: string; n: number }[]>('/api/genres-overview').catch(() => []),
      ])
      topGenres = g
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

  const ZONES = [
    { from: 118, to: 126, label: 'House' },
    { from: 128, to: 140, label: 'Techno' },
    { from: 170, to: 180, label: 'DnB' },
  ]

  const keyCounts = $derived(s ? Object.fromEntries(s.keys.map((k) => [k.value, k.n])) : {})
  const total = $derived(s?.totals.tracks ?? 0)
  const score = $derived(ins && ins.health.tracks ? Math.round((100 * ins.health.clean) / ins.health.tracks) : 0)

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
    if (!s) return []
    const known = FORMAT_ORDER.map((f) => s!.formats.find((x) => x.value === f)).filter((x) => !!x)
    const rest = s.formats.filter((x) => !FORMAT_ORDER.includes(x.value))
    const parts: { key: string; label: string; n: number; color: string; link?: Record<string, string> }[] = known.map((f) => ({
      key: f.value,
      label: f.value.toUpperCase(),
      n: f.n,
      color: formatColor(f.value),
      link: { format: f.value },
    }))
    const other = rest.reduce((a, b) => a + b.n, 0)
    if (other)
      parts.push({
        key: 'other',
        label: rest.length === 1 ? rest[0].value.toUpperCase() : 'Other',
        n: other,
        color: 'var(--series-other)',
        link: rest.length === 1 ? { format: rest[0].value } : undefined,
      })
    return parts
  })
  const quality = $derived(
    s
      ? QUALITY_ORDER.map((q) => ({
          key: q,
          label: VERDICTS[q]?.label ?? q,
          n: s!.quality.find((x) => x.value === q)?.n ?? 0,
          color: QUALITY_COLOR[q],
          ink: q === 'unknown' ? 'var(--text)' : 'var(--on-status)',
          link: { verdict: q },
        }))
      : [],
  )
  const years = $derived(s ? contiguous(s.year_released) : [])
  const bpmRange = (lo: number, hi: number) => navigate('library', { bpm_min: String(lo - 0.5), bpm_max: String(hi + 0.49) })
</script>

<div class="page">
  <PageHeader title="Overview" subtitle="Your library at a glance, and what to do next." />
  {#if error}
    <p class="error">{error}</p>
  {:else if !s || !ins}
    <div class="card health"><Skeleton height="120px" /></div>
    <div class="grid">
      {#each [1, 2, 3, 4] as i (i)}<div class="card"><Skeleton height="180px" /></div>{/each}
    </div>
  {:else}
    <section class="card health">
      <div class="score">
        <svg viewBox="0 0 120 120" width="120" height="120" role="img" aria-label="{score} % of tracks in good shape">
          <circle class="ring-bg" cx="60" cy="60" r="50" />
          <circle
            class="ring"
            cx="60"
            cy="60"
            r="50"
            stroke-dasharray="{(314.16 * score) / 100} 314.16"
            transform="rotate(-90 60 60)"
          />
          <text x="60" y="58" class="score-n">{score}<tspan class="score-p"> %</tspan></text>
          <text x="60" y="80" class="score-l">in good shape</text>
        </svg>
        <p class="why">
          <strong>{ins.health.clean.toLocaleString()}</strong> of {ins.health.tracks.toLocaleString()} tracks are analyzed,
          sound as good as their format, have artist and title, and aren't an extra copy.
        </p>
      </div>

      <div class="next">
        <h2>Next steps</h2>
        {#if steps.length}
          <ul>
            {#each steps.slice(0, 3) as st (st.text)}
              <li>
                <span class={['ico', `tone-${st.tone}`]}><st.icon size={16} /></span>
                <span class="what"><strong>{st.text}</strong><span class="muted">{st.detail}</span></span>
                <button class="small" onclick={st.go}>{st.action} <ArrowRight size={14} /></button>
              </li>
            {/each}
          </ul>
          {#if steps.length > 3}
            <p class="more">
              Also:
              {#each steps.slice(3) as st, i (st.text)}{i ? ' · ' : ''}<button class="link" onclick={st.go}>{st.text}</button>{/each}
            </p>
          {/if}
        {:else}
          <p class="muted">Nothing to do. Your library is in great shape.</p>
        {/if}
      </div>

      <dl class="facts">
        <div><dt>Tracks</dt><dd><a href="#/library">{total.toLocaleString()}</a></dd></div>
        <div><dt>On disk</dt><dd>{bytes(s.totals.size_bytes)}</dd></div>
        <div><dt>Music</dt><dd>{longDuration(s.totals.duration_s)}</dd></div>
        <div>
          <dt>Lossless</dt>
          <dd><a href={href('library', { lossless: true })}>{pct(s.totals.lossless, total)}</a></dd>
        </div>
      </dl>
    </section>

    <div class="grid">
      <ChartCard
        title="Tempo"
        subtitle="Tracks per BPM. Drag across columns to open that range."
        wide
        head={['BPM', 'Tracks']}
        rows={s.bpm.filter((b) => b.n > 0).map((b) => [b.value, b.n])}
      >
        <Histogram data={s.bpm} zones={ZONES} onpick={bpmRange} ariaLabel="Tracks per BPM" height={200} />
      </ChartCard>

      <ChartCard
        title="Keys"
        subtitle="Brighter = more tracks. Click a key to open it."
        head={['Key', 'Tracks']}
        rows={s.keys.toSorted((a, b) => b.n - a.n).map((k) => [k.value, k.n])}
      >
        <div class="wheel">
          <KeyWheel counts={keyCounts} size={280} onpick={(code) => navigate('library', { key: code })} />
        </div>
      </ChartCard>

      <ChartCard
        title="Formats and quality"
        subtitle="Click a part to open those tracks."
        head={['', 'Kind', 'Tracks']}
        rows={[
          ...formats.map((f) => ['Format', f.label, f.n]),
          ...quality.filter((q) => q.n).map((q) => ['Quality', q.label, q.n]),
        ]}
      >
        <div class="stacks">
          <div>
            <h3>Formats</h3>
            <StackedBar parts={formats} ariaLabel="Tracks per format" />
          </div>
          <div>
            <h3>Quality</h3>
            <StackedBar parts={quality} ariaLabel="Tracks per quality verdict" />
          </div>
        </div>
      </ChartCard>

      <ChartCard
        title="How the library grew"
        subtitle="Tracks in total, by the files' dates on disk."
        head={['Month', 'Added']}
        rows={ins.added_by_month.map((m) => [m.value, m.n])}
      >
        {#if ins.added_by_month.length}
          <GrowthChart data={ins.added_by_month} />
        {:else}<p class="muted">No file dates.</p>{/if}
      </ChartCard>

      <ChartCard
        title="Year released"
        subtitle="From the tags. Drag across years to open them."
        head={['Year', 'Tracks']}
        rows={s.year_released.map((y) => [y.value, y.n])}
      >
        {#if years.length}
          <Histogram
            data={years}
            tickEvery={years.length > 24 ? 10 : 5}
            onpick={(lo, hi) => navigate('library', { year_min: String(lo), year_max: String(hi) })}
            ariaLabel="Tracks per release year"
          />
        {:else}<p class="muted">No year tags.</p>{/if}
      </ChartCard>

      <ChartCard title="Genres" subtitle="Your top-level genres; a track counts once per genre." head={['Genre', 'Tracks']} rows={topGenres.map((g) => [g.name, g.n])}>
        {#if topGenres.length}
          <RankedBars
            data={topGenres.map((g) => ({ value: g.name, n: g.n }))}
            {total}
            link={(v) => href('genres', { g: topGenres.find((g) => g.name === v)?.id ?? '' })}
          />
          <p class="small"><a href={href('genres')}>Genre map <ArrowRight size={12} /></a></p>
        {:else}<p class="muted"><FileQuestion size={14} /> No genres yet. <a href={href('genres', { tab: 'unmapped' })}>Map your genre tags</a></p>{/if}
      </ChartCard>

      <ChartCard title="Labels" subtitle="The 12 you own the most of." head={['Label', 'Tracks']} rows={ins.labels.map((g) => [g.value, g.n])}>
        {#if ins.labels.length}
          <RankedBars data={ins.labels} {total} link={(v) => href('library', { label: v })} />
        {:else}<p class="muted">No label tags.</p>{/if}
      </ChartCard>
    </div>
  {/if}
</div>

<style>
  .health {
    display: grid;
    grid-template-columns: minmax(220px, 280px) 1fr auto;
    gap: 1.5rem 2rem;
    align-items: center;
    padding: 1.25rem 1.5rem;
    background:
      radial-gradient(120% 140% at 0% 0%, var(--accent-soft), transparent 55%),
      var(--surface);
  }
  @media (max-width: 1100px) {
    .health {
      grid-template-columns: 1fr;
    }
  }
  .score {
    display: flex;
    align-items: center;
    gap: 1rem;
  }
  .score svg {
    flex: none;
  }
  .ring-bg {
    fill: none;
    stroke: var(--surface-3);
    stroke-width: 10;
  }
  .ring {
    fill: none;
    stroke: var(--accent);
    stroke-width: 10;
    stroke-linecap: round;
    transition: stroke-dasharray 0.8s var(--ease);
  }
  .score-n {
    fill: var(--text);
    font-size: 30px;
    font-weight: 700;
    text-anchor: middle;
    letter-spacing: -0.02em;
  }
  .score-p {
    font-size: 16px;
    font-weight: 600;
    fill: var(--muted);
  }
  .score-l {
    fill: var(--muted);
    font-size: 11px;
    text-anchor: middle;
  }
  .why {
    margin: 0;
    color: var(--muted);
    font-size: 0.85rem;
  }
  .why strong {
    color: var(--text);
  }
  .next h2 {
    margin: 0 0 0.5rem;
    font-size: 0.98rem;
  }
  .next ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 0.35rem;
  }
  .next li {
    display: grid;
    grid-template-columns: 30px 1fr auto;
    align-items: center;
    gap: 0.7rem;
    padding: 0.4rem 0.5rem;
    border-radius: var(--radius);
    background: var(--surface-2);
  }
  .ico {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: color-mix(in srgb, currentColor 14%, transparent);
  }
  .what {
    display: flex;
    flex-direction: column;
    line-height: 1.3;
    min-width: 0;
  }
  .what .muted {
    font-size: 0.82rem;
  }
  .more {
    margin: 0.5rem 0 0;
    font-size: 0.83rem;
    color: var(--muted);
  }
  .facts {
    display: grid;
    grid-template-columns: repeat(2, auto);
    gap: 0.9rem 1.6rem;
    margin: 0;
  }
  .facts dt {
    color: var(--muted);
    font-size: 0.78rem;
  }
  .facts dd {
    margin: 0;
    font-size: 1.3rem;
    font-weight: 650;
    letter-spacing: -0.01em;
  }
  .facts dd a {
    color: var(--text);
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
    gap: 1rem;
    margin-top: 1rem;
  }
  .wheel {
    display: flex;
    justify-content: center;
  }
  .stacks {
    display: grid;
    gap: 1.25rem;
    padding-top: 0.75rem;
  }
  .stacks h3 {
    margin: 0 0 0.45rem;
    font-size: 0.82rem;
    color: var(--muted);
    font-weight: 560;
  }
</style>
