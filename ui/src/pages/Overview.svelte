<script lang="ts">
  import PageHeader from '../components/PageHeader.svelte'
  import Skeleton from '../components/Skeleton.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Stats } from '../lib/api'
  import { bytes, longDuration, VERDICTS } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import Bars from '../components/Bars.svelte'
  import KeyWheel from '../components/KeyWheel.svelte'

  let s = $state<Stats | null>(null)
  let error = $state<string | null>(null)

  async function load() {
    try {
      s = await api.get<Stats>('/api/stats')
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    load()
    return whenJobFinishes(load)
  })

  const keyCounts = $derived(s ? Object.fromEntries(s.keys.map((k) => [k.value, k.n])) : {})
  const pct = (n: number) => (s && s.totals.tracks ? Math.round((100 * n) / s.totals.tracks) : 0)
</script>

<div class="page">
  <PageHeader title="Overview" subtitle="Your library at a glance." />
  {#if error}
    <p class="error">{error}</p>
  {:else if !s}
    <div class="tiles">
      {#each [1, 2, 3, 4] as i (i)}<div class="tile card"><Skeleton height="28px" width="50%" /><div style="height: 8px"></div><Skeleton width="70%" /></div>{/each}
    </div>
  {:else}
    <div class="tiles">
      <a class="tile card" href="#/library">
        <div class="big">{s.totals.tracks.toLocaleString()}</div>
        <div class="muted">tracks</div>
      </a>
      <div class="tile card">
        <div class="big">{bytes(s.totals.size_bytes)}</div>
        <div class="muted">on disk</div>
      </div>
      <div class="tile card">
        <div class="big">{longDuration(s.totals.duration_s)}</div>
        <div class="muted">of music</div>
      </div>
      <a class="tile card" href={href('library', { lossless: true })}>
        <div class="big">{pct(s.totals.lossless)} %</div>
        <div class="muted">lossless</div>
      </a>
      <a class="tile card" href={href('library', { not_analyzed: true })}>
        <div class="big">{pct(s.totals.analyzed)} %</div>
        <div class="muted">analyzed</div>
      </a>
    </div>

    <h2>Problems</h2>
    <div class="tiles">
      <a class="tile card" href={href('library', { verdict: 'fake_lossless' })}>
        <div class="big tone-bad">{s.problems.fake_lossless.toLocaleString()}</div>
        <div class="muted">fake lossless</div>
      </a>
      <a class="tile card" href={href('library', { verdict: 'suspicious' })}>
        <div class="big tone-warn">{s.problems.suspicious.toLocaleString()}</div>
        <div class="muted">suspicious quality</div>
      </a>
      <a class="tile card" href={href('library', { verdict: 'low_bitrate' })}>
        <div class="big tone-warn">{s.problems.low_bitrate.toLocaleString()}</div>
        <div class="muted">low bitrate</div>
      </a>
      <div class="tile card">
        <div class="big">{s.problems.missing_tags.toLocaleString()}</div>
        <div class="muted">without artist or title tag</div>
      </div>
      <a class="tile card" href={href('library', { in_duplicates: true })}>
        <div class="big">{s.problems.duplicate_groups.toLocaleString()}</div>
        <div class="muted">
          duplicate groups{s.problems.reclaimable_bytes ? ` · ${bytes(s.problems.reclaimable_bytes)} to free` : ''}
        </div>
      </a>
    </div>
    {#if s.problems.duplicate_groups === 0}
      <p class="muted small">Duplicates are found in the next milestone (cleanup).</p>
    {/if}

    <div class="grid">
      <section class="card">
        <h2>BPM</h2>
        <Bars data={s.bpm} vertical link={(v) => href('library', { bpm_min: v - 0.5, bpm_max: v + 0.49 })} />
      </section>
      <section class="card">
        <h2>Keys</h2>
        <div class="wheel">
          <KeyWheel
            counts={keyCounts}
            size={260}
            onpick={(code) => navigate('library', { key: code })}
          />
        </div>
      </section>
      <section class="card">
        <h2>Formats</h2>
        <Bars data={s.formats} label={(v) => v.toUpperCase()} link={(v) => href('library', { format: v })} />
        <h2>Quality</h2>
        <Bars
          data={s.quality}
          label={(v) => VERDICTS[v]?.label ?? v}
          link={(v) => href('library', { verdict: v })}
        />
      </section>
      <section class="card">
        <h2>Year released (tag)</h2>
        {#if s.year_released.length}
          <Bars
            data={s.year_released}
            vertical
            tickEvery={5}
            link={(v) => href('library', { year_min: v, year_max: v })}
          />
        {:else}<p class="muted">No year tags.</p>{/if}
        <h2>Year added (file date)</h2>
        <Bars data={s.year_added} vertical tickEvery={2} />
      </section>
    </div>
  {/if}
</div>

<style>
  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
    gap: 0.75rem;
  }
  .tile {
    color: var(--text);
    padding: 0.8rem 1rem;
  }
  a.tile:hover {
    border-color: var(--accent);
    text-decoration: none;
  }
  .big {
    font-size: 1.6rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
    gap: 1rem;
    margin-top: 1.5rem;
  }
  section h2:first-child {
    margin-top: 0;
  }
  .wheel {
    display: flex;
    justify-content: center;
  }
  .small {
    font-size: 0.85rem;
  }
</style>
