<script lang="ts">
  import { api, errorText, type TrackDetail } from '../lib/api'
  import * as f from '../lib/format'
  import { showKey } from '../lib/keys'
  import { prefs } from '../lib/prefs.svelte'
  import { currentTime, play, player, seek } from '../lib/player.svelte'
  import { X } from '@lucide/svelte'
  import Artwork from './Artwork.svelte'
  import KeyChip from './KeyChip.svelte'
  import Skeleton from './Skeleton.svelte'
  import Waveform from './Waveform.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { href } from '../lib/router.svelte'
  import Spectrum from './Spectrum.svelte'

  let { trackId, onclose }: { trackId: number; onclose: () => void } = $props()

  let t = $state<TrackDetail | null>(null)
  let error = $state<string | null>(null)
  let note = $state<string | null>(null)
  let showSpectrum = $state(false)

  async function load(id: number) {
    error = null
    note = null
    try {
      const d = await api.get<TrackDetail>(`/api/tracks/${id}`)
      if (id === trackId) t = d
    } catch (e) {
      if (id === trackId) error = errorText(e)
    }
  }

  $effect(() => {
    showSpectrum = false
    load(trackId)
  })

  async function reveal() {
    try {
      await api.post(`/api/tracks/${trackId}/reveal`)
    } catch (e) {
      note = errorText(e)
    }
  }

  async function reanalyze() {
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { track_ids: [trackId], force: true } })
      note = 'Re-analysis queued: see the status bar.'
    } catch (e) {
      note = errorText(e)
    }
  }

  function extra(analyzer: string): Record<string, unknown> {
    return t?.analysis_runs.find((r) => r.analyzer === analyzer)?.extra ?? {}
  }

  const tagCompare = $derived.by(() => {
    const e = extra('tempo_key')
    return {
      bpmDiffers: e.tag_bpm_agrees === false,
      keyDiffers: e.tag_key_agrees === false,
      candidates: (e.key_candidates as [string, number][] | undefined) ?? [],
    }
  })
  const isCurrent = $derived(!!t && player.track?.id === t.id)
  const verdict = $derived(t?.quality_verdict ? f.VERDICTS[t.quality_verdict] : null)
</script>

<aside>
  <div class="top">
    <button class="icon close" onclick={onclose} title="Close (Esc)" aria-label="Close"><X size={17} /></button>
  </div>
  {#if error}
    <p class="error">{error}</p>
  {:else if !t}
    <div class="loading"><Skeleton width="96px" height="96px" radius="var(--radius-lg)" /><Skeleton lines={3} /></div>
  {:else}
    <header>
      <div class="cover">
        <Artwork trackId={t.id} size={96} seed={t.artist} radius="var(--radius-lg)" />
        <button class="playbig" onclick={() => t && play(t)} title="Preview" aria-label="Play">
          <PlayIcon playing={isCurrent && player.playing} size={18} />
        </button>
      </div>
      <div class="names">
        <div class="title">{t.title ?? t.filename}</div>
        {#if t.mix}<div class="mixname">{t.mix}</div>{/if}
        <div class="artist">{t.artist ?? 'Unknown artist'}</div>
        <div class="chips">
          {#if t.bpm}<span class="chip num">{f.bpm(t.bpm)} BPM</span>{/if}
          <KeyChip code={t.key_camelot} />
          {#if t.duration_s}<span class="chip num">{f.duration(t.duration_s)}</span>{/if}
        </div>
      </div>
    </header>
    {#if t.status === 'present'}
      <div class="wave">
        <Waveform
          trackId={t.id}
          duration={t.duration_s ?? 0}
          position={isCurrent ? player.time : null}
          getPosition={currentTime}
          animate={isCurrent && player.playing}
          onseek={(s) => (isCurrent ? seek(s) : t && play(t, { startAt: s }))}
          height={56}
        />
      </div>
    {/if}
    <div class="actions">
      <button class="small" onclick={reveal}>Show in folder</button>
      <button class="small" onclick={reanalyze}>Re-analyze</button>
      {#if t.status === 'present'}
        <button class="small" onclick={() => quarantineTracks([trackId], () => load(trackId))} title="Move to the quarantine folder (can be undone)"
          >Quarantine…</button
        >
      {/if}
    </div>
    {#if note}<p class="muted small">{note}</p>{/if}
    {#if t.status !== 'present'}
      <p class="tone-warn">This file is {t.status} (last seen {f.date(t.last_seen_at as string)}).</p>
    {/if}

    <h2>Analysis</h2>
    <dl class="facts">
      <dt>BPM</dt>
      <dd>
        {f.bpm(t.bpm) || '–'}
        {#if t.tag_bpm}<span class="muted">· tag {f.bpm(t.tag_bpm)}</span>{/if}
        {#if tagCompare.bpmDiffers}<span class="badge tone-warn">differs from tag</span>{/if}
      </dd>
      <dt>Key</dt>
      <dd>
        {showKey(t.key_camelot) || '–'}
        {#if t.key}<span class="muted">({prefs.keyNotation === 'camelot' ? t.key : `${t.key_camelot} · ${t.key}`})</span>{/if}
        {#if t.tag_key}<span class="muted">· tag {t.tag_key}</span>{/if}
        {#if tagCompare.keyDiffers}<span class="badge tone-warn">differs from tag</span>{/if}
      </dd>
      {#if tagCompare.candidates.length > 1}
        <dt>Other keys</dt>
        <dd class="muted">{tagCompare.candidates.slice(1).map(([k]) => showKey(k)).join(', ')}</dd>
      {/if}
      <dt>Key certainty</dt>
      <dd>{t.key_confidence !== null ? `${Math.round(t.key_confidence * 100)} %` : '–'}</dd>
      <dt>Energy</dt>
      <dd>{f.energy(t.energy) || '–'} <span class="muted">/ 10 (compared with your library)</span></dd>
      <dt>Loudness</dt>
      <dd>{t.lufs !== null ? `${f.num(t.lufs)} LUFS` : '–'}</dd>
      <dt>Peak</dt>
      <dd>
        {t.peak_db !== null ? `${f.num(t.peak_db)} dBFS` : '–'}
        {#if t.clipping_ratio && t.clipping_ratio > 0.001}<span class="badge tone-warn">clipping</span>{/if}
      </dd>
    </dl>

    <h2>Quality</h2>
    <dl class="facts">
      <dt>Verdict</dt>
      <dd>
        {#if verdict}<span class="badge tone-{verdict.tone}">{verdict.label}</span>
          <div class="muted small">{verdict.help}</div>{:else}–{/if}
      </dd>
      <dt>Cutoff</dt>
      <dd>{t.cutoff_hz ? `${(t.cutoff_hz / 1000).toFixed(1)} kHz` : '–'}</dd>
    </dl>
    {#if showSpectrum}
      <Spectrum trackId={t.id} />
    {:else}
      <button class="small" onclick={() => (showSpectrum = true)}>Show spectrum</button>
    {/if}

    <h2>File</h2>
    <dl class="facts">
      <dt>Path</dt>
      <dd class="mono">{t.path}</dd>
      <dt>Format</dt>
      <dd>
        {(t.ext ?? '').toUpperCase()} · {t.codec ?? '?'}{t.sample_rate ? ` · ${t.sample_rate / 1000} kHz` : ''}{t.bit_depth
          ? ` · ${t.bit_depth}-bit`
          : ''}{t.bitrate_kbps ? ` · ${t.bitrate_kbps} kbps ${t.bitrate_mode ?? ''}` : ''}
      </dd>
      <dt>Length</dt>
      <dd>{f.duration(t.duration_s)}</dd>
      <dt>Size</dt>
      <dd>{f.bytes(t.size_bytes)}</dd>
      <dt>File date</dt>
      <dd>{f.fileDate(t.mtime_ns)}</dd>
    </dl>

    <h2>Tags</h2>
    <dl class="facts">
      {#each [['Album', t.album], ['Album artist', t.album_artist], ['Label', t.label], ['Catalog no.', t.catalog_no], ['Year', t.year], ['Genre', t.genre_tag], ['ISRC', t.isrc], ['Comment', t.comment]] as [name, value] (name)}
        {#if value}
          <dt>{name}</dt>
          <dd>{value}</dd>
        {/if}
      {/each}
      <dt>Artwork</dt>
      <dd>{t.has_artwork ? 'yes' : 'no'}</dd>
    </dl>

    {#if t.duplicate_groups.length}
      <h2>Duplicates <a class="small-link" href={href('duplicates')}>review</a></h2>
      {#each t.duplicate_groups as g (g.id)}
        <table class="plain small">
          <tbody>
            {#each g.members as m (m.id)}
              <tr class={{ me: m.id === t.id }}>
                <td>{m.id === g.keeper_track_id ? '★' : ''}</td>
                <td>{(m.ext ?? '').toUpperCase()} {f.bitrate({ ...m, bit_depth: null })}</td>
                <td>{f.duration(m.duration_s)}</td>
                <td class="mono path" title={m.path}>{m.path}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/each}
    {/if}

    {#if t.issues.length}
      <h2>Issues</h2>
      <ul>
        {#each t.issues as i (i.id)}
          <li class={{ muted: i.status !== 'open' }}>
            {i.details?.text ?? i.kind}{#if i.status !== 'open'} <span class="muted">({i.status})</span>{/if}
          </li>
        {/each}
      </ul>
    {/if}

    <h2>Analysis runs</h2>
    <table class="plain small">
      <tbody>
        {#each t.analysis_runs as r (r.analyzer)}
          <tr>
            <td>{r.analyzer}</td>
            <td class="muted">v{r.version}</td>
            <td class={{ 'tone-ok': r.status === 'ok', 'tone-bad': r.status === 'failed' }}>{r.status}</td>
            <td class="muted">{r.duration_ms !== null ? `${r.duration_ms} ms` : ''}</td>
          </tr>
          {#if r.error}<tr><td colspan="4" class="error">{r.error}</td></tr>{/if}
        {:else}
          <tr><td class="muted">Not analyzed yet.</td></tr>
        {/each}
      </tbody>
    </table>
  {/if}
</aside>

<style>
  aside {
    height: 100%;
    overflow: auto;
    padding: 0.5rem 1rem 2rem;
    background: var(--surface);
    border-left: 1px solid var(--border);
  }
  .top {
    display: flex;
    justify-content: flex-end;
  }
  header {
    display: flex;
    gap: 0.9rem;
    align-items: flex-start;
  }
  .loading {
    display: flex;
    gap: 0.9rem;
  }
  .cover {
    position: relative;
    flex: none;
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
  }
  .playbig {
    position: absolute;
    right: 6px;
    bottom: 6px;
    width: 36px;
    height: 36px;
    padding: 0;
    border-radius: 50%;
    background: var(--accent);
    color: var(--accent-text);
    border: none;
    box-shadow: var(--shadow-sm);
    opacity: 0.92;
  }
  .playbig:hover:not(:disabled) {
    background: var(--accent-hover);
    opacity: 1;
    transform: scale(1.06);
  }
  .names {
    min-width: 0;
    padding-top: 0.15rem;
  }
  .title {
    font-weight: 650;
    font-size: 1.1rem;
    letter-spacing: -0.01em;
    line-height: 1.25;
  }
  .mixname {
    color: var(--muted);
    font-size: 0.9rem;
  }
  .artist {
    color: var(--muted);
    margin-top: 0.15rem;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem;
    margin-top: 0.5rem;
  }
  .chip {
    font-size: 0.78rem;
    font-weight: 600;
    padding: 0 0.45rem;
    line-height: 1.55;
    border-radius: 999px;
    background: var(--surface-3);
  }
  .wave {
    margin: 1rem 0 0.25rem;
  }
  .actions {
    display: flex;
    gap: 0.5rem;
    margin: 0.75rem 0 0.25rem;
  }
  h2 {
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin: 1.25rem 0 0.4rem;
  }
  .small-link {
    text-transform: none;
    letter-spacing: 0;
    font-weight: normal;
    margin-left: 0.4rem;
  }
  .small {
    font-size: 0.85rem;
  }
  .badge {
    margin-left: 0.3rem;
  }
  .path {
    max-width: 220px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  tr.me {
    color: var(--accent);
  }
  ul {
    margin: 0;
    padding-left: 1.2rem;
  }
</style>
