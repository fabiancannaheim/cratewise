<script lang="ts">
  // The track drawer: cover, waveform, the numbers that matter at a glance, other copies
  // of the song, playlists it's in, then the details (quality, file, tags, analysis).
  import {
    Archive,
    ChevronRight,
    Copy,
    FolderOpen,
    ListMusic,
    RotateCw,
    Star,
    TriangleAlert,
    X,
  } from '@lucide/svelte'
  import { api, errorText, type TrackDetail } from '../lib/api'
  import * as f from '../lib/format'
  import { MUSICAL, showKey } from '../lib/keys'
  import { STATUS } from '../lib/match'
  import { currentTime, fromList, play, player, seek, type Playing } from '../lib/player.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import Artwork from './Artwork.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import FormatBadge from './FormatBadge.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import QualityIcon from './QualityIcon.svelte'
  import Skeleton from './Skeleton.svelte'
  import Spectrum from './Spectrum.svelte'
  import TrackFields from './TrackFields.svelte'
  import TrackGenres from './TrackGenres.svelte'
  import TrackIdentity from './TrackIdentity.svelte'
  import Waveform from './Waveform.svelte'

  let {
    trackId,
    onclose,
    onopen,
  }: { trackId: number; onclose: () => void; onopen?: (id: number) => void } = $props()

  let t = $state<TrackDetail | null>(null)
  let error = $state<string | null>(null)
  let showSpectrum = $state(false)

  async function load(id: number) {
    error = null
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
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function reanalyze() {
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { track_ids: [trackId], force: true } })
      toast('Analysis queued: progress is shown in the sidebar.')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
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

  type Member = TrackDetail['duplicate_groups'][number]['members'][number]
  /** The other files of the same song (from duplicate groups), best first. */
  const copies = $derived.by(() => {
    if (!t) return []
    const seen = new Set<number>([t.id])
    const out: (Member & { keeper: boolean })[] = []
    for (const g of t.duplicate_groups)
      for (const m of g.members)
        if (!seen.has(m.id)) {
          seen.add(m.id)
          out.push({ ...m, keeper: m.id === g.keeper_track_id })
        }
    return out
  })
  const isKeeper = $derived(!!t && t.duplicate_groups.some((g) => g.keeper_track_id === t!.id))
  const copyList = $derived(fromList(copies as unknown as Playing[]))

  function folderOf(path: string): string {
    const parts = path.split(/[\\/]/)
    return parts.slice(-3, -1).join(' / ')
  }
</script>

<aside>
  {#if error}
    <div class="pad">
      <button class="icon close" onclick={onclose} title="Close (Esc)" aria-label="Close"><X size={17} /></button>
      <p class="error">{error}</p>
    </div>
  {:else if !t}
    <div class="pad loading">
      <Skeleton width="132px" height="132px" radius="var(--radius-lg)" />
      <Skeleton lines={3} />
    </div>
  {:else}
    <section class="hero">
      <img
        class="backdrop"
        src="/api/tracks/{t.id}/artwork?size=160"
        alt=""
        onerror={(e) => ((e.currentTarget as HTMLElement).style.display = 'none')}
      />
      <button class="icon close" onclick={onclose} title="Close (Esc)" aria-label="Close"><X size={17} /></button>
      <div class="cover">
        <Artwork trackId={t.id} size={132} seed={t.artist} radius="var(--radius-lg)" />
        <button class="playbig" onclick={() => t && play(t)} title="Play" aria-label="Play">
          <PlayIcon playing={isCurrent && player.playing} size={20} />
        </button>
      </div>
      <div class="names">
        <div class="title">{t.title ?? t.filename}</div>
        {#if t.mix}<div class="mixname">{t.mix}</div>{/if}
        <div class="artist">{t.artist ?? 'Unknown artist'}</div>
        <div class="meta">{[t.genre_names, t.label, t.year].filter(Boolean).join(' · ')}</div>
      </div>
    </section>

    <div class="pad">
      {#if t.status === 'present'}
        <div class="wave">
          <Waveform
            trackId={t.id}
            duration={t.duration_s ?? 0}
            position={isCurrent ? player.time : null}
            getPosition={currentTime}
            animate={isCurrent && player.playing}
            onseek={(s) => (isCurrent ? seek(s) : t && play(t, { startAt: s }))}
            height={60}
          />
        </div>
      {:else}
        <p class="gone">
          <TriangleAlert size={15} /> This file is {t.status} (last seen {f.date(t.last_seen_at as string)}).
        </p>
      {/if}

      <div class="actions">
        <button class="small" onclick={reveal}><FolderOpen size={14} /> Show in folder</button>
        <button class="small" onclick={reanalyze}><RotateCw size={14} /> Analyze again</button>
        {#if t.status === 'present'}
          <button
            class="small ghost danger"
            onclick={() => quarantineTracks([trackId], () => load(trackId))}
            title="Move to the quarantine folder (can be undone)"><Archive size={14} /> Quarantine…</button
          >
        {/if}
      </div>

      <div class="tiles">
        <div class="tile">
          <div class="label">BPM</div>
          <div class="value num">{f.bpm(t.bpm) || '–'}</div>
          <div class={['sub', { warn: tagCompare.bpmDiffers }]}>
            {#if t.tag_bpm}tag {f.bpm(t.tag_bpm)}{tagCompare.bpmDiffers ? ' · differs' : ''}{:else}&nbsp;{/if}
          </div>
        </div>
        <div class="tile">
          <div class="label">Key</div>
          <div class="value"><KeyChip code={t.key_camelot} />{#if !t.key_camelot}–{/if}</div>
          <div class={['sub', { warn: tagCompare.keyDiffers }]}>
            {#if t.key_camelot}{t.key ?? MUSICAL[t.key_camelot] ?? ''}{/if}{t.key_confidence !== null
              ? ` · ${Math.round(t.key_confidence * 100)} % sure`
              : ''}
          </div>
        </div>
        <div class="tile">
          <div class="label">Energy</div>
          <div class="value"><EnergyMeter value={t.energy} size="md" />{#if t.energy === null}–{/if}</div>
          <div class="sub num">{t.energy !== null ? `${f.energy(t.energy)} / 10` : ''}</div>
        </div>
        <div class="tile">
          <div class="label">Loudness</div>
          <div class="value num">{t.lufs !== null ? f.num(t.lufs) : '–'}<small>LUFS</small></div>
          <div class={['sub', { warn: (t.clipping_ratio ?? 0) > 0.001 }]}>
            {t.peak_db !== null ? `peak ${f.num(t.peak_db)} dB` : ''}{(t.clipping_ratio ?? 0) > 0.001 ? ' · clipping' : ''}
          </div>
        </div>
        <div class="tile">
          <div class="label">Quality</div>
          <div class="value q"><QualityIcon verdict={t.quality_verdict} label size={17} />{#if !verdict}–{/if}</div>
          <div class="sub">{t.cutoff_hz ? `sound up to ${(t.cutoff_hz / 1000).toFixed(1)} kHz` : ''}</div>
        </div>
        <div class="tile">
          <div class="label">File</div>
          <div class="value fmt">
            <FormatBadge ext={t.ext} lossless={t.is_lossless} /> <span class="num">{f.bitrate(t)}</span>
          </div>
          <div class="sub num">{f.duration(t.duration_s)} · {f.bytes(t.size_bytes)}</div>
        </div>
      </div>

      {#if copies.length}
        <h2>
          <Copy size={14} /> Other copies <span class="count">{copies.length}</span>
          <a class="more" href={href('duplicates')}>Review <ChevronRight size={13} /></a>
        </h2>
        {#if isKeeper}<p class="hint">This file is the one Cratewise suggests keeping.</p>{/if}
        <ul class="list">
          {#each copies as m (m.id)}
            <li>
              <button
                class="play"
                aria-label="Play"
                onclick={() => play(m as unknown as Playing, { list: copyList })}
              >
                <PlayIcon playing={player.track?.id === m.id && player.playing} size={11} />
              </button>
              <button class="row" onclick={() => onopen?.(m.id)} title={m.path}>
                <span class="line1">
                  <FormatBadge ext={m.ext} lossless={m.is_lossless} />
                  <span class="num">{f.bitrate(m)}</span>
                  <span class="faint num">{f.duration(m.duration_s)}</span>
                  {#if m.keeper}<span class="keep" title="Suggested to keep"
                      ><Star size={12} fill="currentColor" /> keep</span
                    >{/if}
                  <QualityIcon verdict={m.quality_verdict} size={13} />
                </span>
                <span class="line2">{folderOf(m.path)}</span>
              </button>
            </li>
          {/each}
        </ul>
      {/if}

      {#if t.playlists?.length}
        <h2><ListMusic size={14} /> In playlists <span class="count">{t.playlists.length}</span></h2>
        <ul class="list">
          {#each t.playlists as p (p.id)}
            <li>
              <a class="row pl" href={href('playlists', { id: p.id })}>
                <span class="dot" style:background={STATUS[p.status].color} title={STATUS[p.status].label}></span>
                <span class="grow">{p.name}</span>
                <span class="faint num">#{p.positions.map((x) => x + 1).join(', #')}</span>
              </a>
            </li>
          {/each}
        </ul>
      {/if}

      {#if t.issues.some((i) => i.status === 'open')}
        <h2><TriangleAlert size={14} /> Issues</h2>
        <ul class="issues">
          {#each t.issues.filter((i) => i.status === 'open') as i (i.id)}
            <li>{i.details?.text ?? i.kind}</li>
          {/each}
        </ul>
      {/if}

      <details open>
        <summary>Details</summary>
        <div class="genre-row">
          <span class="glabel">Genre</span>
          <div><TrackGenres trackId={t.id} copies={copies.map((c) => c.id)} /></div>
        </div>
        <TrackFields trackId={t.id} onchange={() => load(trackId)} />
      </details>

      <details>
        <summary>Found online</summary>
        <TrackIdentity trackId={t.id} onchange={() => load(trackId)} />
      </details>

      <details>
        <summary>Sound quality</summary>
        <dl class="facts">
          <dt>Verdict</dt>
          <dd>{#if verdict}{verdict.label} <div class="faint small">{verdict.help}</div>{:else}–{/if}</dd>
          <dt>Cutoff</dt>
          <dd>{t.cutoff_hz ? `${(t.cutoff_hz / 1000).toFixed(1)} kHz` : '–'}</dd>
        </dl>
        {#if showSpectrum}
          <Spectrum trackId={t.id} />
        {:else}
          <button class="small" onclick={() => (showSpectrum = true)}>Show spectrum</button>
        {/if}
      </details>

      <details>
        <summary>Key &amp; tempo details</summary>
        <dl class="facts">
          <dt>Key</dt>
          <dd>
            {showKey(t.key_camelot) || '–'}{#if t.key}<span class="muted"> ({t.key})</span>{/if}
            {#if t.tag_key}<span class="muted">· tag {t.tag_key}</span>{/if}
          </dd>
          {#if tagCompare.candidates.length > 1}
            <dt>Other keys</dt>
            <dd class="chips">
              {#each tagCompare.candidates.slice(1) as [k] (k)}<KeyChip code={k} size="sm" />{/each}
            </dd>
          {/if}
          <dt>Tempo certainty</dt>
          <dd>{t.bpm_confidence !== null ? `${Math.round(t.bpm_confidence * 100)} %` : '–'}</dd>
        </dl>
      </details>

      <details>
        <summary>File</summary>
        <dl class="facts">
          <dt>Path</dt>
          <dd class="mono">{t.path}</dd>
          <dt>Format</dt>
          <dd>
            {(t.ext ?? '').toUpperCase()} · {t.codec ?? '?'}{t.sample_rate ? ` · ${t.sample_rate / 1000} kHz` : ''}{t.bit_depth
              ? ` · ${t.bit_depth}-bit`
              : ''}{t.bitrate_kbps ? ` · ${t.bitrate_kbps} kbps ${t.bitrate_mode ?? ''}` : ''}
          </dd>
          <dt>Size</dt>
          <dd>{f.bytes(t.size_bytes)}</dd>
          <dt>File date</dt>
          <dd>{f.fileDate(t.mtime_ns)}</dd>
        </dl>
      </details>

      <details>
        <summary>More tags</summary>
        <dl class="facts">
          {#each [['Album artist', t.album_artist], ['Genre', t.genre_tag], ['Comment', t.comment]] as [name, value] (name)}
            {#if value}
              <dt>{name}</dt>
              <dd>{value}</dd>
            {/if}
          {/each}
          <dt>Artwork</dt>
          <dd>{t.has_artwork ? 'embedded' : 'none embedded'}</dd>
        </dl>
      </details>

      <details>
        <summary>Analysis runs</summary>
        <table class="plain small">
          <tbody>
            {#each t.analysis_runs as r (r.analyzer)}
              <tr>
                <td>{r.analyzer}</td>
                <td class="muted">v{r.version}</td>
                <td class={{ 'tone-ok': r.status === 'ok', 'tone-bad': r.status === 'failed' }}>{r.status}</td>
                <td class="muted num">{r.duration_ms !== null ? `${r.duration_ms} ms` : ''}</td>
              </tr>
              {#if r.error}<tr><td colspan="4" class="error">{r.error}</td></tr>{/if}
            {:else}
              <tr><td class="muted">Not analyzed yet.</td></tr>
            {/each}
          </tbody>
        </table>
      </details>
    </div>
  {/if}
</aside>

<style>
  aside {
    position: relative;
    height: 100%;
    overflow: auto;
    background: var(--surface);
    border-left: 1px solid var(--border);
  }
  .pad {
    padding: 0 1.1rem 2rem;
  }
  .loading {
    display: flex;
    gap: 1rem;
    padding-top: 1.1rem;
  }
  .close {
    position: absolute;
    top: 0.6rem;
    right: 0.6rem;
    z-index: 2;
  }
  /* hero: the cover over a blurred copy of itself */
  .hero {
    position: relative;
    display: flex;
    gap: 1rem;
    align-items: flex-end;
    padding: 1.6rem 1.1rem 1.1rem;
    overflow: hidden;
    isolation: isolate;
  }
  .backdrop {
    position: absolute;
    inset: -40px;
    width: calc(100% + 80px);
    height: calc(100% + 80px);
    object-fit: cover;
    filter: blur(36px) saturate(1.3);
    opacity: 0.38;
    z-index: -1;
  }
  .hero::after {
    content: '';
    position: absolute;
    inset: 0;
    background: linear-gradient(to bottom, transparent 30%, var(--surface));
    z-index: -1;
  }
  .cover {
    position: relative;
    flex: none;
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
  }
  .playbig {
    position: absolute;
    right: 8px;
    bottom: 8px;
    width: 40px;
    height: 40px;
    padding: 0;
    border-radius: 50%;
    background: var(--accent);
    color: var(--accent-text);
    border: none;
    box-shadow: var(--shadow-sm);
  }
  .playbig:hover:not(:disabled) {
    background: var(--accent-hover);
    border: none;
    transform: scale(1.06);
  }
  .names {
    min-width: 0;
    padding-bottom: 0.2rem;
  }
  .title {
    font-weight: 700;
    font-size: 1.2rem;
    letter-spacing: -0.015em;
    line-height: 1.2;
    overflow-wrap: anywhere;
  }
  .mixname {
    color: var(--muted);
    margin-top: 0.1rem;
  }
  .artist {
    margin-top: 0.35rem;
    font-weight: 550;
  }
  .meta {
    color: var(--faint);
    font-size: 0.82rem;
    margin-top: 0.15rem;
  }
  .wave {
    margin: 0.3rem 0 0.8rem;
  }
  .gone {
    display: flex;
    gap: 0.4rem;
    align-items: center;
    color: var(--warn);
  }
  .actions {
    display: flex;
    gap: 0.4rem;
    flex-wrap: wrap;
  }
  .tiles {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.5rem;
    margin: 1rem 0 0.5rem;
  }
  .tile {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    padding: 0.55rem 0.65rem;
    min-width: 0;
  }
  .tile .label {
    font-size: 0.68rem;
    font-weight: 620;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--faint);
  }
  .tile .value {
    font-size: 1.25rem;
    font-weight: 680;
    letter-spacing: -0.01em;
    min-height: 1.9rem;
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }
  .tile .value small {
    font-size: 0.7rem;
    color: var(--muted);
    font-weight: 560;
    margin-left: 0.25rem;
  }
  .tile .value.q,
  .tile .value.fmt {
    font-size: 0.9rem;
    font-weight: 600;
  }
  .tile .sub {
    font-size: 0.74rem;
    color: var(--faint);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .tile .sub.warn {
    color: var(--warn);
  }
  h2 {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.85rem;
    margin: 1.3rem 0 0.5rem;
    color: var(--text);
  }
  h2 :global(svg) {
    color: var(--muted);
  }
  .count {
    font-size: 0.72rem;
    color: var(--muted);
    background: var(--surface-3);
    border-radius: 999px;
    padding: 0 0.4rem;
  }
  .more {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    font-size: 0.8rem;
    font-weight: 500;
  }
  .hint {
    margin: -0.2rem 0 0.4rem;
    font-size: 0.8rem;
    color: var(--muted);
  }
  .list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }
  .list li {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  .play {
    flex: none;
    width: 26px;
    height: 26px;
    padding: 0;
    border-radius: 50%;
    color: var(--muted);
  }
  .row {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 0.1rem;
    text-align: left;
    padding: 0.35rem 0.55rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    font-weight: 450;
    color: var(--text);
  }
  .row:hover {
    text-decoration: none;
    border-color: var(--border-strong);
  }
  .line1 {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.85rem;
  }
  .line2 {
    font-size: 0.75rem;
    color: var(--faint);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .keep {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    color: var(--warn);
    font-size: 0.75rem;
    font-weight: 600;
  }
  .pl {
    flex-direction: row;
    align-items: center;
    gap: 0.55rem;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex: none;
  }
  .grow {
    flex: 1;
    min-width: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .issues {
    margin: 0;
    padding-left: 1.1rem;
    color: var(--warn);
  }
  details {
    margin-top: 0.6rem;
    border-top: 1px solid var(--border);
    padding-top: 0.6rem;
  }
  details:first-of-type {
    margin-top: 1.3rem;
  }
  summary {
    cursor: pointer;
    font-weight: 600;
    font-size: 0.85rem;
    color: var(--muted);
    list-style: none;
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
  summary::-webkit-details-marker {
    display: none;
  }
  summary::before {
    content: '';
    width: 6px;
    height: 6px;
    border-right: 1.5px solid currentColor;
    border-bottom: 1.5px solid currentColor;
    transform: rotate(-45deg);
    transition: transform var(--fast) var(--ease);
  }
  details[open] summary::before {
    transform: rotate(45deg);
  }
  summary:hover {
    color: var(--text);
  }
  details > :global(:not(summary)) {
    margin-top: 0.6rem;
  }
  .chips {
    display: flex;
    gap: 0.3rem;
    flex-wrap: wrap;
  }
  .small {
    font-size: 0.85rem;
  }
  .genre-row {
    display: grid;
    grid-template-columns: 7.5rem 1fr;
    gap: 0.75rem;
    margin-bottom: 0.5rem;
  }
  .glabel {
    color: var(--muted);
    font-size: 0.85rem;
    padding-top: 0.2rem;
  }
</style>
