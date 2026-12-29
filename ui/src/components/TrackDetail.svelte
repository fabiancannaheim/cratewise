<script lang="ts">
  // Beside the Library's list: the song it stands on. Listen and understand first; everything
  // technical is folded away below. It is the player and the details in one.
  import { ChevronRight, Disc3, SkipBack, SkipForward, Star, TriangleAlert, X } from '@lucide/svelte'
  import type { Snippet } from 'svelte'
  import { api, errorText, type Track, type TrackDetail, type TrackPage } from '../lib/api'
  import * as f from '../lib/format'
  import { MUSICAL, showKey } from '../lib/keys'
  import { STATUS } from '../lib/match'
  import { remember, remembered } from '../lib/folds.svelte'
  import { currentTime, fromList, play, player, resume, seek, type Neighbours, type Playing } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import Artwork from './Artwork.svelte'
  import FormatBadge from './FormatBadge.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import QualityIcon from './QualityIcon.svelte'
  import Skeleton from './Skeleton.svelte'
  import SoundProfile, { type Heard, type Trait } from './SoundProfile.svelte'
  import Volume from './Volume.svelte'
  import Proof from './Proof.svelte'
  import TrackFields from './TrackFields.svelte'
  import TrackLabels from './TrackLabels.svelte'
  import TrackGenres from './TrackGenres.svelte'
  import TrackIdentity from './TrackIdentity.svelte'
  import Waveform from './Waveform.svelte'
  import PartsStrip from './cues/PartsStrip.svelte'
  import type { Part } from '../lib/cues.svelte'
  import CueMarks from './cues/CueMarks.svelte'

  let { trackId, row, reload = 0, neighbours, actions, onclose, onopen, onstep, onmixes }: {
    trackId: number
    /** What the list already knows: shown at once, before the rest is loaded. */
    row?: Track
    reload?: number
    /** Previous / next in the list it was picked from. */
    neighbours?: Neighbours
    actions: Snippet<[Track]>
    onclose: () => void
    onopen: (id: number) => void
    onstep?: (by: 1 | -1) => void
    onmixes: (t: Track) => void
  } = $props()

  let full = $state<TrackDetail | null>(null)
  let error = $state<string | null>(null)
  let showProof = $state(false)
  const t = $derived(full?.id === trackId ? full : null)
  const s = $derived<Track | null>(t ?? (row?.id === trackId ? row : null))

  const PARTS = 'song:'
  const isOpen = (id: string, start: boolean) => remembered(PARTS + id, start)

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
        if (id !== trackId) return
        const own = new Set([id, ...copies.map((c) => c.id)])
        const off = (x: Track) => Math.abs((x.energy ?? 0.5) - (energy ?? 0.5)) + Math.abs((x.bpm ?? bpm) - bpm) / 20
        // Each song once: several copies of it are no choice.
        const song = (x: { artist: string | null; title: string | null }) => `${x.artist}|${x.title}`.toLowerCase()
        const seen = new Set([song(s!)])
        mixes = r.items
          .filter((x) => !own.has(x.id))
          .sort((x, y) => off(x) - off(y))
          .filter((x) => !seen.has(song(x)) && seen.add(song(x)))
          .slice(0, 4)
      })
      .catch(() => {})
  })
  const mixList = $derived(fromList(mixes))

  // What the sound models heard (M13), and the closest tracks. Empty until they have run.
  let heard = $state<Heard | null>(null)
  let traits = $state<Trait[]>([])
  let alike = $state<Track[]>([])
  $effect(() => {
    const id = trackId
    heard = null
    traits = []
    alike = []
    if (!t) return
    api
      .get<{ sound: Heard | null; traits: Trait[]; similar: Track[] }>(`/api/tracks/${id}/sound`)
      .then((r) => {
        if (id !== trackId) return
        heard = r.sound
        traits = r.traits
        alike = r.similar
      })
      .catch(() => {})
  })
  const alikeList = $derived(fromList(alike))

  async function load(id: number) {
    error = null
    try {
      const d = await api.get<TrackDetail>(`/api/tracks/${id}`)
      if (id === trackId) full = d
    } catch (e) {
      if (id === trackId) error = errorText(e)
    }
  }

  // Passing many rows with the arrow keys asks only for the one it rests on.
  let last: number | undefined
  $effect(() => {
    const id = trackId
    void reload
    if (id !== last) showProof = false
    const wait = id !== last && row?.id === id ? 140 : 0
    last = id
    const timer = setTimeout(() => load(id), wait)
    return () => clearTimeout(timer)
  })

  function extra(analyzer: string): Record<string, unknown> {
    return t?.analysis_runs.find((r) => r.analyzer === analyzer)?.extra ?? {}
  }

  const parts = $derived((extra('parts').parts ?? []) as Part[])
  const tagCompare = $derived.by(() => {
    const e = extra('tempo_key')
    return {
      bpmDiffers: e.tag_bpm_agrees === false,
      keyDiffers: e.tag_key_agrees === false,
      candidates: (e.key_candidates as [string, number][] | undefined) ?? [],
    }
  })
  const isCurrent = $derived(player.track?.id === trackId)
  const about = $derived(s ? [s.label, s.year].filter(Boolean).join(', ') : '')
  const file = $derived.by(() => {
    if (!s) return ''
    const kind = `${(s.ext ?? '').toUpperCase()} ${f.bitrate(s)}`.trim()
    const v = s.quality_verdict
    return `${kind}, ${!v ? 'sound not checked yet' : v === 'ok' ? 'sounds as good as it should' : (f.VERDICTS[v]?.label ?? v).toLowerCase()}`
  })
  const open = $derived(t?.issues.filter((i) => i.status === 'open') ?? [])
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

  function goTo(at: number) {
    if (isCurrent) seek(at)
    else if (s) play(s, { startAt: at, list: neighbours })
  }
  function playFrom(at: number) {
    goTo(at)
    if (isCurrent) resume()
  }
</script>

{#snippet small(x: Playing, list: ReturnType<typeof fromList>, facts: 'mix' | 'copy' | 'alike', m?: (typeof copies)[number])}
  <li>
    <button class="cover" aria-label="Play {x.title}" onclick={() => play(x, { list })}>
      <Artwork trackId={x.id} size={40} seed={x.artist} radius="var(--radius-sm)" />
      <span class={['over', { on: player.track?.id === x.id }]}><PlayIcon playing={player.track?.id === x.id && player.playing} size={12} /></span>
    </button>
    <button class="open" onclick={() => onopen(x.id)} title={m?.path ?? 'Show this song'}>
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

{#snippet part(id: string, title: string, start: boolean, body: Snippet, note?: string | number)}
  {@const on = isOpen(id, start)}
  <div class="part">
    <h3>
      <button aria-expanded={on} onclick={() => remember(PARTS + id, !on)}><span class={['chev', { on }]}><ChevronRight size={16} /></span>{title}</button>
      {#if note}<span class="num muted">{note}</span>{/if}
    </h3>
    {#if on}<div class="body">{@render body()}</div>{/if}
  </div>
{/snippet}

{#snippet mixing()}
  {#if mixes.length}
    <ul class="list">{#each mixes as x (x.id)}{@render small(x, mixList, 'mix')}{/each}</ul>
    <button class="link all" onclick={() => t && onmixes(t)}>Show all that fit</button>
  {:else}<p class="muted">{s?.bpm && s.key_camelot ? 'Nothing in your library fits its key and tempo yet.' : 'Shown once tempo and key are known.'}</p>{/if}
{/snippet}
{#snippet similar()}
  <ul class="list">{#each alike.slice(0, 4) as x (x.id)}{@render small(x, alikeList, 'alike')}{/each}</ul>
  <a class="all" href={href('library', { like: trackId, sort: 'like' })}>Show all that sound alike</a>
{/snippet}
{#snippet others()}
  <ul class="list">{#each copies as m (m.id)}{@render small(m as unknown as Playing, copyList, 'copy', m)}{/each}</ul>
  <a class="all" href={href('duplicates')}>Compare the copies</a>
{/snippet}
{#snippet lists()}
  {#if t}<ul class="checks">
    {#each t.playlists as p (p.id)}
      <li><i style:background={STATUS[p.status].fill} title={STATUS[p.status].label}></i><a class="clip" href={href('playlists', { id: p.id })}>{p.name}</a></li>
    {/each}
  </ul>{/if}
{/snippet}
{#snippet mood()}<TrackLabels {trackId} copies={copies.map((c) => c.id)} />{/snippet}
{#snippet details()}
  <TrackFields {trackId} onchange={() => load(trackId)} />
  <h4>Found online</h4>
  <TrackIdentity {trackId} onchange={() => load(trackId)} />
{/snippet}
{#snippet sound()}
  {#if t}
    <ul class="checks">
              {#if t.peak_db !== null}
                {@const clips = (t.clipping_ratio ?? 0) > 0.001}
                <li><QualityIcon verdict={clips ? 'low_bitrate' : 'ok'} /><span><strong>{clips ? 'Clips in places' : 'No clipping'}</strong>, peak {f.num(t.peak_db)} dB</span></li>
              {/if}
              <li><QualityIcon verdict={copies.length && !isKeeper ? 'unknown' : 'ok'} />
                <span><strong>{copies.length ? (isKeeper ? 'Best copy you own' : 'You own a better copy') : 'Only copy you own'}</strong>, {(t.ext ?? '').toUpperCase()} {f.bitrate(t)}</span></li>
    </ul>
            {#if showProof && t.status === 'present'}<Proof copies={[{ id: t.id, name: t.title ?? t.filename }]} />{/if}
            {#if traits.length}<SoundProfile {heard} {traits} />{/if}
            {#if t.kick_hz && t.kick_ms}<p title="Measured, about half a semitone exact">Kick around <strong>{f.note(t.kick_hz)}</strong> <span class="muted num">({Math.round(t.kick_hz)} Hz), {Math.round(t.kick_ms)} ms long</span></p>{/if}
            {#if t.tuning !== null}<p title="Measured from the notes: how the song is tuned against 440 Hz">Tuned to <strong>A = {Math.round(440 * 2 ** (t.tuning / 1200))} Hz</strong>{#if Math.abs(t.tuning) >= 5} <span class="muted num">({Math.abs(Math.round(t.tuning))} cents {t.tuning < 0 ? 'low' : 'high'})</span>{/if}</p>{/if}
            {#if !showProof}
              <p class="muted">See how high the sound reaches, and hear only what’s above the cutoff: that’s where a file made from an MP3 gives itself away.</p>
              <button disabled={t.status !== 'present'} onclick={() => (showProof = true)}>Show the proof</button>
            {/if}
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
      <dt>Loudness</dt>
      <dd>{t.lufs != null ? `${f.num(t.lufs)} LUFS` : '–'}</dd>
    </dl>
  {/if}
{/snippet}
{#snippet fileFacts()}
  {#if t}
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
    <h4>Analysis</h4>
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
  {/if}
{/snippet}

<section class="song-panel" aria-label="Track">
  <button class="icon close" onclick={onclose} title="Hide the panel (I)" aria-label="Hide the panel"><X size={18} /></button>
  {#if error && !s}
    <h2>This song didn't load</h2>
    <p class="muted">{error}</p>
    <button onclick={() => load(trackId)}>Try again</button>
  {:else if !s}
    <div class="art"><Skeleton width="100%" height="200px" radius="var(--radius-lg)" /></div>
    <Skeleton lines={3} />
  {:else}
    <div class="head">
    <div class="art"><Artwork trackId={s.id} size="fill" seed={s.artist} radius="var(--radius-lg)" /></div>
    <div class="who">
      <h2 title={s.title ?? s.filename} tabindex="-1">{s.title ?? s.filename}{#if s.mix}{' '}<span>{s.mix}</span>{/if}</h2>
      <p class="artist">{s.artist ?? 'Unknown artist'}</p>
    </div>
    </div>

    {#if s.status === 'present'}
      {#if isCurrent && player.error}<p class="error">{player.error}</p>{/if}
      <CueMarks {trackId} duration={s.duration_s ?? 0} onplay={playFrom}>
      <Waveform
        {trackId}
        duration={s.duration_s ?? 0}
        position={isCurrent ? player.time : null}
        getPosition={currentTime}
        animate={isCurrent && player.playing}
        onseek={goTo}
        height={68}
      />
      </CueMarks>
      {#if parts.length > 1}<PartsStrip {parts} seconds={s.duration_s ?? 0} position={isCurrent ? player.time : -1} onplay={(ms) => playFrom(ms / 1000)} />
      {:else if !t && s.intro_bars !== null}<div class="partsroom"></div>{/if}
      <div class="transport">
        <button class="icon" aria-label="Previous" title="Previous song" disabled={!onstep} onclick={() => onstep?.(-1)}><SkipBack size={18} fill="currentColor" /></button>
        <button class="primary go" aria-label={isCurrent && player.playing ? 'Pause' : 'Play'} title="Play / pause (Space)" onclick={() => s && play(s, { list: neighbours })}><PlayIcon playing={isCurrent && player.playing} size={22} /></button>
        <button class="icon" aria-label="Next" title="Next song" disabled={!onstep} onclick={() => onstep?.(1)}><SkipForward size={18} fill="currentColor" /></button>
        <span class="num clock">{isCurrent ? `${f.duration(player.time)} / ` : ''}{f.duration(s.duration_s)}</span>
        <Volume />
      </div>
    {:else}
      <p class="gone"><TriangleAlert size={16} /> This file is {s.status}{t ? ` (last seen ${f.date(t.last_seen_at as string)})` : ''}.</p>
    {/if}

    <dl class="big">
      <div title={s.tag_bpm ? `The tag says ${f.bpm(s.tag_bpm)}` : undefined}>
        <dt class={{ warn: tagCompare.bpmDiffers }}>{tagCompare.bpmDiffers ? `BPM, tag ${f.bpm(s.tag_bpm)}` : 'BPM'}</dt><dd class="num">{f.bpm(s.bpm) || '–'}</dd>
      </div>
      <div title={t?.key ? `${t.key}${t.tag_key ? `, the tag says ${t.tag_key}` : ''}` : undefined}>
        <dt class={{ warn: tagCompare.keyDiffers }}>{tagCompare.keyDiffers ? `Key, tag ${s.tag_key}` : 'Key'}</dt><dd><KeyChip code={s.key_camelot} />{#if !s.key_camelot}–{/if}</dd>
      </div>
      <div title="10 is the most intense tenth of your library"><dt>Energy</dt><dd>{s.energy == null ? '–' : f.feel(s.energy)}</dd></div>
    </dl>

    <div class="genre">{#if t}<TrackGenres {trackId} copies={copies.map((c) => c.id)} tag={false} />{/if}</div>
    <p class="muted">{#if s.album}<a href={href('album', { of: s.id })} title="Every song you own from this album"><Disc3 size={14} /> {s.album}</a><br />{/if}{#if about}{about}<br />{/if}{file}</p>
    {#each open as i (i.id)}<p class="gone"><TriangleAlert size={16} /> {i.details?.text ?? i.kind}</p>{/each}
    <div class="actions">{@render actions(s)}</div>

    {#if t}
      <div class="parts">
        {#if copies.length}{@render part('copies', isKeeper ? 'Other copies, this is the best' : 'Other copies', true, others, copies.length)}{/if}
        {@render part('mix', 'Mixes well with', true, mixing)}
        {#if alike.length}{@render part('alike', 'Sounds like this', false, similar)}{/if}
        {#if t.playlists?.length}{@render part('lists', 'In your playlists', false, lists, t.playlists.length)}{/if}
        {@render part('mood', 'Mood and moment', false, mood)}
        {@render part('details', 'Details', false, details)}
        {@render part('sound', 'Sound quality', false, sound)}
        {@render part('file', 'File', false, fileFacts)}
      </div>
    {/if}
  {/if}
</section>

<style>
  .song-panel {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    height: 100%;
    padding: var(--s-6);
    overflow: hidden auto;
    background: var(--surface);
  }
  .song-panel > :global(*) {
    flex-shrink: 0;
  }
  .close {
    position: absolute;
    top: var(--s-4);
    right: var(--s-4);
  }
  .art {
    width: min(100% - var(--control) - var(--s-4), 25vh);
  }
  .head {
    display: grid;
    gap: var(--s-5);
  }
  /* Little height (beside charts, or a small window): the cover moves beside the name. */
  @container song (max-height: 640px) {
    .head {
      grid-template-columns: 88px minmax(0, 1fr);
      align-items: center;
      padding-right: var(--control);
    }
    .art {
      width: 88px;
    }
  }
  p {
    margin: 0;
  }
  h2 {
    display: -webkit-box;
    overflow: hidden;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    -webkit-box-orient: vertical;
    margin: 0;
    font-size: var(--t-4);
    line-height: 1.25;
    outline: none;
    overflow-wrap: anywhere;
  }
  h2 span {
    font-weight: 400;
    color: var(--muted);
  }
  .artist {
    margin-top: var(--s-2);
    color: var(--muted);
  }
  /* Where the parts will be, so nothing jumps when they arrive. */
  .partsroom {
    height: var(--control);
    margin-top: var(--s-2);
  }
  .transport {
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
  .go {
    width: var(--control-l);
    height: var(--control-l);
    padding: 0;
    border-radius: 50%;
  }
  .clock {
    margin-left: auto;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .gone {
    display: flex;
    gap: var(--s-4);
    color: var(--warn);
  }
  .big {
    display: flex;
    gap: var(--s-7);
    margin: 0;
  }
  .big dt {
    font-size: var(--t-1);
    color: var(--muted);
  }
  .big dt.warn {
    color: var(--warn);
  }
  .big dd {
    display: flex;
    align-items: center;
    min-height: 28px;
    margin: 0;
    font-size: var(--t-4);
    font-weight: 600;
  }
  .genre {
    min-height: var(--control);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .parts {
    margin-top: var(--s-3);
  }
  .part {
    border-top: 1px solid var(--border);
  }
  h3 {
    display: flex;
    align-items: center;
    margin: 0;
    font-size: var(--t-3);
  }
  h3 button {
    flex: 1;
    justify-content: flex-start;
    min-height: var(--control-l);
    padding: 0;
    background: none;
    font-size: inherit;
    font-weight: 600;
  }
  h3 button:hover:not(:disabled) {
    background: none;
    text-decoration: underline;
  }
  h4 {
    margin: var(--s-5) 0 0;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .chev {
    display: flex;
    color: var(--muted);
    transition: transform var(--fast) var(--ease);
  }
  .chev.on {
    transform: rotate(90deg);
  }
  .body {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--s-4);
    padding: 0 0 var(--s-6);
  }
  .all {
    justify-self: start;
    font-size: var(--t-2);
    color: var(--muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .checks li {
    display: grid;
    grid-template-columns: 16px 1fr;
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
    margin: var(--s-4) var(--s-1);
    border-radius: 50%;
  }
  .list li {
    display: grid;
    grid-template-columns: 40px minmax(0, 1fr) auto auto;
    align-items: center;
    gap: var(--s-4);
    min-height: 52px;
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
    color: var(--picture-text);
    background: var(--picture);
    opacity: 0;
  }
  .over.on,
  .cover:hover .over,
  .cover:focus-visible .over {
    opacity: 0.88;
  }
  .open {
    display: grid;
    justify-content: stretch;
    min-height: 0;
    min-width: 0;
    padding: 0;
    text-align: left;
    line-height: 1.35;
    background: none;
  }
  .open:hover:not(:disabled) {
    background: none;
    text-decoration: underline;
    text-underline-offset: 2px;
  }
  .sub {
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
    font-size: var(--t-2);
  }
  .keys {
    display: flex;
    gap: var(--s-4);
  }
  .path {
    user-select: all;
  }
</style>
