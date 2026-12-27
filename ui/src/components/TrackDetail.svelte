<script lang="ts">
  // The deck under the list: one track with its big waveform, the numbers that matter at a
  // glance, and tabs for the rest. It is the player and the details in one, and it never
  // narrows the list or the filters.
  import { Archive, FolderOpen, RotateCw, Star, TriangleAlert, X } from '@lucide/svelte'
  import { api, errorText, type Track, type TrackDetail, type TrackPage } from '../lib/api'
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
  import SoundProfile, { type Heard } from './SoundProfile.svelte'
  import Transport from './Transport.svelte'
  import Volume from './Volume.svelte'
  import Proof from './Proof.svelte'
  import TrackFields from './TrackFields.svelte'
  import TrackLabels from './TrackLabels.svelte'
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
  let showProof = $state(false)

  const TABS = [
    { id: 'overview', label: 'Overview' },
    { id: 'details', label: 'Details' },
    { id: 'sound', label: 'Sound' },
    { id: 'mood', label: 'Mood' },
    { id: 'file', label: 'File' },
  ] as const
  type Tab = (typeof TABS)[number]['id']
  const TAB_KEY = 'cratewise.deck-tab'
  let tab = $state<Tab>((localStorage.getItem(TAB_KEY) as Tab | null) ?? 'overview')
  function setTab(id: Tab) {
    tab = id
    localStorage.setItem(TAB_KEY, id)
  }
  function tabKey(e: KeyboardEvent) {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    e.preventDefault()
    e.stopPropagation()
    const next = TABS[(TABS.findIndex((x) => x.id === tab) + step + TABS.length) % TABS.length].id
    setTab(next)
    document.getElementById(`tab-${next}`)?.focus()
  }

  // Tracks that mix with this one: a key next to it on the wheel and a tempo within 3 %.
  // Closest energy first, so a set keeps its level.
  let mixes = $state<Track[]>([])
  $effect(() => {
    const id = t?.id
    const { bpm, key_camelot: key, energy } = t ?? {}
    mixes = []
    if (!id || !bpm || !key) return
    api
      .get<TrackPage>('/api/tracks', { compatible_with: key, bpm_min: bpm * 0.97, bpm_max: bpm * 1.03, limit: 200 })
      .then((r) => {
        if (id !== t?.id) return
        const own = new Set([id, ...copies.map((c) => c.id)])
        const off = (x: Track) => Math.abs((x.energy ?? 0.5) - (energy ?? 0.5)) + Math.abs((x.bpm ?? bpm) - bpm) / 20
        // Each song once: several copies of it are no choice.
        const song = (x: { artist: string | null; title: string | null }) => `${x.artist}|${x.title}`.toLowerCase()
        const seen = new Set([song(t!)])
        mixes = r.items
          .filter((x) => !own.has(x.id))
          .sort((x, y) => off(x) - off(y))
          .filter((x) => !seen.has(song(x)) && seen.add(song(x)))
          .slice(0, 5)
      })
      .catch(() => {})
  })
  const mixList = $derived(fromList(mixes))

  // What the sound models heard (M13), and the closest tracks. Empty until they have run.
  let heard = $state<Heard | null>(null)
  let alike = $state<Track[]>([])
  $effect(() => {
    const id = trackId
    heard = null
    alike = []
    api
      .get<{ sound: Heard | null; similar: Track[] }>(`/api/tracks/${id}/sound`)
      .then((r) => {
        if (id !== trackId) return
        heard = r.sound
        alike = r.similar
      })
      .catch(() => {})
  })
  const alikeList = $derived(fromList(alike))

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
    showProof = false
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
      toast('Analysis queued: progress is shown on the left.')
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

{#snippet small(x: Playing, list: ReturnType<typeof fromList>, facts: 'mix' | 'copy' | 'alike', m?: (typeof copies)[number])}
  <li>
    <button class="cover" aria-label="Play {x.title}" onclick={() => play(x, { list })}>
      <Artwork trackId={x.id} size={30} seed={x.artist} radius="var(--radius-sm)" />
      <span class={['over', { on: player.track?.id === x.id }]}><PlayIcon playing={player.track?.id === x.id && player.playing} size={12} /></span>
    </button>
    <button class="open" onclick={() => onopen?.(x.id)} title={m?.path ?? 'Show this track'}>
      {#if facts === 'copy' && m}
        <span class="clip"><FormatBadge ext={m.ext} lossless={m.is_lossless} /> <span class="num">{f.bitrate(m)}</span>
          {#if m.keeper}<span class="keep"><Star size={11} fill="currentColor" /> best</span>{/if}</span>
        <span class="clip sub">{folderOf(m.path)}</span>
      {:else}
        <span class="clip">{x.title}</span>
        <span class="clip sub">{x.artist ?? 'Unknown artist'}</span>
      {/if}
    </button>
    {#if m}<QualityIcon verdict={m.quality_verdict} size={14} />{:else}
      <span class="num muted">{x.bpm?.toFixed(0)}</span><span class="k"><KeyChip code={x.key_camelot} size="sm" /></span>
    {/if}
  </li>
{/snippet}

<section class="deck" aria-label="Track">
  <button class="icon close" onclick={onclose} title="Close (Esc)" aria-label="Close"><X size={16} /></button>
  {#if error}
    <div class="failed">
      <p>This track didn't load: {error}</p>
      <button onclick={() => load(trackId)}>Try again</button>
    </div>
  {:else if !t}
    <div class="left"><Skeleton width="208px" height="208px" radius="var(--radius)" /></div>
    <div class="top"><Skeleton height="84px" /></div>
    <div class="who"><Skeleton lines={3} /></div>
  {:else}
    <div class="left">
      <Artwork trackId={t.id} size={208} seed={t.artist} radius="var(--radius)" />
      <div class="tools">
        <button class="ghost small" onclick={reveal}><FolderOpen size={14} /> Show in folder</button>
        <button class="icon" onclick={reanalyze} title="Analyze again" aria-label="Analyze again"><RotateCw size={14} /></button>
        {#if t.status === 'present'}
          <button class="icon" onclick={() => quarantineTracks([trackId], () => load(trackId))} title="Quarantine… (can be undone)" aria-label="Quarantine…"><Archive size={14} /></button>
        {/if}
      </div>
    </div>

    <div class="top">
      {#if t.status === 'present'}
        <Transport big current={isCurrent} onplay={() => t && play(t)} />
        {#if isCurrent && player.error}
          <p class="error">{player.error}</p>
        {:else}
          <Waveform
            trackId={t.id}
            duration={t.duration_s ?? 0}
            position={isCurrent ? player.time : null}
            getPosition={currentTime}
            animate={isCurrent && player.playing}
            onseek={(s) => (isCurrent ? seek(s) : t && play(t, { startAt: s }))}
            height={92}
          />
        {/if}
        <div class="clock">
          <strong class="num">{f.duration(isCurrent ? player.time : 0)}</strong>
          <span class="num muted">{f.duration(t.duration_s)}</span>
          <Volume />
        </div>
      {:else}
        <p class="gone"><TriangleAlert size={16} /> This file is {t.status} (last seen {f.date(t.last_seen_at as string)}).</p>
      {/if}
    </div>

    <div class="who">
      <h2 title={t.title ?? t.filename}>{t.title ?? t.filename}</h2>
      <p class="clip">{[t.artist ?? 'Unknown artist', t.mix].filter(Boolean).join(' · ')}</p>
      <dl class="big">
        <div title={t.tag_bpm ? `The tag says ${f.bpm(t.tag_bpm)}` : undefined}>
          <dd class="num">{t.bpm?.toFixed(1) ?? '–'}</dd><dt class={{ warn: tagCompare.bpmDiffers }}>{tagCompare.bpmDiffers ? `tag ${f.bpm(t.tag_bpm)}` : 'BPM'}</dt>
        </div>
        <div title={t.key ? `${t.key}${t.tag_key ? `, the tag says ${t.tag_key}` : ''}` : undefined}>
          <dd class="key"><KeyChip code={t.key_camelot} size="sm" />{#if !t.key_camelot}–{/if}</dd><dt class={{ warn: tagCompare.keyDiffers }}>{tagCompare.keyDiffers ? `tag ${t.tag_key}` : 'Key'}</dt>
        </div>
        <div><dd class="num">{f.energy(t.energy) || '–'}</dd><dt>Energy</dt></div>
        <div><dd class="num">{f.num(t.lufs) || '–'}</dd><dt>Loudness</dt></div>
      </dl>
      <TrackGenres trackId={t.id} copies={copies.map((c) => c.id)} tag={false} />
    </div>

    <div class="more">
      <div class="tabs own" role="tablist" aria-label="Track details" tabindex="-1" onkeydown={tabKey}>
        {#each TABS as x (x.id)}
          <button id="tab-{x.id}" role="tab" aria-selected={tab === x.id} aria-controls="tabpanel" tabindex={tab === x.id ? 0 : -1} onclick={() => setTab(x.id)}>{x.label}</button>
        {/each}
      </div>
      <div class={['panel', tab]} id="tabpanel" role="tabpanel" aria-labelledby="tab-{tab}" tabindex="0">
        {#if tab === 'overview'}
          <div>
            <h3>Sound check</h3>
            <ul class="checks">
              <li><QualityIcon verdict={t.quality_verdict ?? 'unknown'} />
                <span>{#if verdict}<strong>{t.quality_verdict === 'ok' ? 'As good as it claims' : verdict.label}</strong>{t.cutoff_hz ? `, sound up to ${(t.cutoff_hz / 1000).toFixed(1)} kHz` : ''}{:else}Not checked yet{/if}</span></li>
              {#if t.peak_db !== null}
                {@const clips = (t.clipping_ratio ?? 0) > 0.001}
                <li><QualityIcon verdict={clips ? 'low_bitrate' : 'ok'} /><span><strong>{clips ? 'Clips in places' : 'No clipping'}</strong>, peak {f.num(t.peak_db)} dB</span></li>
              {/if}
              <li><QualityIcon verdict={copies.length && !isKeeper ? 'unknown' : 'ok'} />
                <span><strong>{copies.length ? (isKeeper ? 'Best copy you own' : 'You own a better copy') : 'Only copy you own'}</strong>, {(t.ext ?? '').toUpperCase()} {f.bitrate(t)}</span></li>
              {#each t.issues.filter((i) => i.status === 'open') as i (i.id)}
                <li><span class="tone-warn"><TriangleAlert size={15} /></span><span>{i.details?.text ?? i.kind}</span></li>
              {/each}
            </ul>
            {#if t.playlists?.length}
              <h3>In {t.playlists.length === 1 ? 'one playlist' : `${t.playlists.length} playlists`}</h3>
              <ul class="checks">
                {#each t.playlists as p (p.id)}
                  <li><i style:background={STATUS[p.status].fill} title={STATUS[p.status].label}></i><a class="clip" href={href('playlists', { id: p.id })}>{p.name}</a></li>
                {/each}
              </ul>
            {/if}
          </div>
          <div>
            {#if copies.length}
              <h3>Other copies <a href={href('duplicates')}>Compare</a></h3>
              <ul class="list">{#each copies as m (m.id)}{@render small(m as unknown as Playing, copyList, 'copy', m)}{/each}</ul>
            {/if}
            {#if alike.length}
              <h3>Sounds like this <a href={href('library', { like: t.id, sort: 'like' })}>Show all</a></h3>
              <ul class="list">{#each alike.slice(0, 3) as x (x.id)}{@render small(x, alikeList, 'alike')}{/each}</ul>
            {/if}
            {#if mixes.length}
              <h3>Mixes well with this</h3>
              <ul class="list">{#each mixes as x (x.id)}{@render small(x, mixList, 'mix')}{/each}</ul>
            {:else if !copies.length}
              <h3>Mixes well with this</h3>
              <p class="muted">{t.bpm && t.key_camelot ? 'Nothing in your library fits its key and tempo yet.' : 'Shown once tempo and key are known.'}</p>
            {/if}
          </div>
        {:else if tab === 'mood'}
          <div class="wide"><TrackLabels trackId={t.id} copies={copies.map((c) => c.id)} /></div>
        {:else if tab === 'details'}
          <div><TrackFields trackId={t.id} onchange={() => load(trackId)} /></div>
          <div>
            <h3>Found online</h3>
            <TrackIdentity trackId={t.id} onchange={() => load(trackId)} />
          </div>
        {:else if tab === 'sound'}
          <div>
            {#if showProof && t.status === 'present'}<Proof copies={[{ id: t.id, name: t.title ?? t.filename }]} />{/if}
            {#if heard}<SoundProfile {heard} />{/if}
            {#if !showProof}
              <p class="muted">See how high the sound reaches, and hear only what’s above the cutoff: that’s where a file made from an MP3 gives itself away.</p>
              <button disabled={t.status !== 'present'} onclick={() => (showProof = true)}>Show the proof</button>
            {/if}
          </div>
          <dl class="facts">
            <dt>Quality</dt>
            <dd>{#if verdict}{verdict.label}<div class="faint">{verdict.help}</div>{:else}Not checked yet{/if}</dd>
            <dt>Sound up to</dt>
            <dd>{t.cutoff_hz ? `${(t.cutoff_hz / 1000).toFixed(1)} kHz` : '–'}</dd>
            <dt>Key</dt>
            <dd>
              {showKey(t.key_camelot) || '–'}{#if t.key}<span class="muted"> ({t.key})</span>{/if}{t.key_confidence !== null ? `, ${Math.round(t.key_confidence * 100)} % sure` : ''}
              {#if t.tag_key}<span class="muted">· tag {t.tag_key}</span>{/if}
            </dd>
            {#if tagCompare.candidates.length > 1}
              <dt>Could also be</dt>
              <dd class="keys">{#each tagCompare.candidates.slice(1) as [k] (k)}<KeyChip code={k} size="sm" />{/each}</dd>
            {/if}
            <dt>Tempo</dt>
            <dd>{f.bpm(t.bpm) || '–'}{t.bpm_confidence !== null ? `, ${Math.round(t.bpm_confidence * 100)} % sure` : ''}{#if t.tag_bpm}<span class="muted"> · tag {f.bpm(t.tag_bpm)}</span>{/if}</dd>
          </dl>
        {:else}
          <dl class="facts">
            <dt>Path</dt>
            <dd class="path">{t.path}</dd>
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
            {#each [['Album artist', t.album_artist], ['Genre tag', t.genre_tag], ['Comment', t.comment]] as [name, value] (name)}
              {#if value}<dt>{name}</dt><dd>{value}</dd>{/if}
            {/each}
            <dt>Artwork</dt>
            <dd>{t.has_artwork ? 'In the file' : 'None in the file'}</dd>
          </dl>
          <div>
            <h3>Analysis</h3>
            <table class="plain">
              <tbody>
                {#each t.analysis_runs as r (r.analyzer)}
                  <tr>
                    <td>{r.analyzer}</td>
                    <td class="muted">v{r.version}</td>
                    <td class={{ 'tone-bad': r.status === 'failed' }}>{r.status}</td>
                    <td class="muted num">{r.duration_ms !== null ? `${r.duration_ms} ms` : ''}</td>
                  </tr>
                  {#if r.error}<tr><td colspan="4" class="error">{r.error}</td></tr>{/if}
                {:else}
                  <tr><td class="muted">Not analyzed yet.</td></tr>
                {/each}
              </tbody>
            </table>
          </div>
        {/if}
      </div>
    </div>
  {/if}
</section>

<style>
  .deck {
    position: relative;
    flex: none;
    display: grid;
    grid-template-columns: 208px minmax(260px, 1fr) minmax(0, 2.1fr);
    grid-template-rows: 92px minmax(0, 1fr);
    gap: var(--s-5) var(--s-7);
    height: clamp(324px, 44vh, 392px);
    padding: var(--s-6) var(--s-6) 0;
    background: var(--surface-2);
    border-top: 1px solid var(--border-strong);
    animation: cw-rise var(--slow) var(--ease);
  }
  .close {
    position: absolute;
    top: var(--s-2);
    right: var(--s-2);
    z-index: 2;
  }
  .left {
    grid-row: 1 / 3;
  }
  .tools {
    display: flex;
    align-items: center;
    margin: var(--s-4) 0 0 calc(var(--s-4) * -1);
  }
  .tools button:first-child {
    min-height: var(--control);
    margin-right: auto;
  }
  .top {
    grid-column: 2 / 4;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: center;
    gap: var(--s-6);
    padding-right: var(--s-8);
  }
  .clock {
    width: 108px;
    display: grid;
    justify-items: end;
    gap: var(--s-1);
  }
  .clock strong {
    font-size: var(--t-4);
    font-weight: 600;
    line-height: 1.1;
  }
  .gone {
    grid-column: 1 / -1;
    display: flex;
    align-items: center;
    gap: var(--s-4);
    color: var(--warn);
  }
  .who {
    min-width: 0;
    overflow: auto;
    scrollbar-width: none;
    padding-bottom: var(--s-5);
  }
  h2 {
    margin: 0;
    font-size: var(--t-5);
    font-weight: 700;
    letter-spacing: -0.012em;
    line-height: 1.12;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .who p {
    margin: var(--s-2) 0 0;
    font-size: var(--t-3);
    color: var(--muted);
  }
  .big {
    display: flex;
    gap: var(--s-7);
    margin: var(--s-5) 0;
  }
  .big div {
    display: flex;
    flex-direction: column;
  }
  .big dd {
    margin: 0;
    font-size: var(--t-5);
    font-weight: 600;
    line-height: 1.15;
  }
  .big dt {
    font-size: var(--t-2);
    color: var(--faint);
  }
  .big .warn {
    color: var(--warn);
  }
  .more {
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .tabs {
    flex: none;
    display: flex;
    gap: var(--s-6);
    border-bottom: 1px solid var(--border);
    outline: none;
  }
  .tabs button {
    position: relative;
    min-height: 26px;
    padding: 0 0 var(--s-3);
    background: none;
    border-radius: 0;
    color: var(--muted);
  }
  .tabs button:hover {
    color: var(--text);
  }
  .tabs button[aria-selected='true'] {
    color: var(--text);
    font-weight: 600;
  }
  .tabs button[aria-selected='true']::after {
    content: '';
    position: absolute;
    inset: auto 0 -1px;
    height: 2px;
    background: var(--accent);
  }
  .panel {
    flex: 1;
    min-height: 0;
    overflow: auto;
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    align-content: start;
    gap: var(--s-7);
    padding: var(--s-5) 0 var(--s-6);
    /* Fades out at the bottom: there may be more to scroll to. */
    mask-image: linear-gradient(black calc(100% - var(--s-6)), transparent);
  }
  .wide {
    grid-column: 1 / -1;
  }
  .panel > * {
    min-width: 0;
  }
  .details {
    grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  }
  h3 {
    display: flex;
    justify-content: space-between;
    margin: 0 0 var(--s-3);
    font-size: var(--t-2);
    color: var(--faint);
  }
  h3 a {
    font-weight: 400;
    color: var(--muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  ul + h3 {
    margin-top: var(--s-5);
  }
  .checks li {
    display: grid;
    grid-template-columns: 15px 1fr;
    align-items: start;
    gap: var(--s-4);
    padding: var(--s-1) 0;
    color: var(--muted);
  }
  .checks strong {
    font-weight: 600;
    color: var(--text);
  }
  .checks i {
    width: 8px;
    height: 8px;
    margin: var(--s-3) var(--s-1);
    border-radius: 50%;
  }
  .list li {
    display: grid;
    grid-template-columns: 30px 1fr auto auto;
    align-items: center;
    gap: var(--s-4);
    min-height: 36px;
  }
  .cover {
    position: relative;
    min-height: 0;
    padding: 0;
    background: none;
  }
  .over {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    border-radius: var(--radius-sm);
    color: var(--accent-text);
    background: var(--accent);
    opacity: 0;
  }
  .over.on,
  .cover:hover .over,
  .cover:focus-visible .over {
    opacity: 1;
  }
  .open {
    display: grid;
    justify-content: stretch;
    min-height: 0;
    min-width: 0;
    padding: 0;
    text-align: left;
    line-height: 1.25;
    background: none;
  }
  .open:hover:not(:disabled) {
    background: none;
    text-decoration: underline;
    text-underline-offset: 2px;
  }
  .sub {
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--muted);
  }
  .k {
    min-width: 28px;
  }
  .keep {
    color: var(--ok);
    margin-left: var(--s-3);
  }
  .facts {
    align-content: start;
  }
  .keys {
    display: flex;
    gap: var(--s-4);
  }
  .path {
    user-select: all;
  }
  .panel p {
    margin: 0 0 var(--s-4);
  }
  .failed {
    grid-column: 1 / -1;
    grid-row: 1 / 3;
    display: grid;
    place-content: center;
    justify-items: center;
  }
  @media (max-width: 1240px) {
    .deck {
      grid-template-columns: 148px minmax(210px, 1fr) minmax(0, 1.7fr);
      gap: var(--s-5) var(--s-6);
    }
    .left :global(.art) {
      width: 148px !important;
      height: 148px !important;
    }
    .big {
      gap: var(--s-6);
    }
    .big dd {
      font-size: var(--t-4);
    }
  }
</style>
