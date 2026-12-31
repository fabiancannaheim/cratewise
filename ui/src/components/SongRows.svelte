<script lang="ts">
  // Songs as plain rows, all played from their covers: cover, title and artist, a word on
  // each (`note`), tempo, key, energy, length. For lists that are looked at, not sorted.
  import type { Track } from '../lib/api'
  import * as f from '../lib/format'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import { ROW, ui } from '../lib/ui.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import PlayCover from './PlayCover.svelte'

  let { songs, note, lead, label }: {
    songs: Track[]
    note?: (t: Track) => string
    /** In front of each row, for example its number. */
    lead?: (t: Track) => string
    label: string
  } = $props()
  const thumb = $derived(ROW[ui.density] - 12)
  const list = $derived(fromList(songs as unknown as Playing[]))
</script>

<ol aria-label={label} class={{ led: lead }} style:--thumb="{thumb}px">
  {#each songs as t (t.id)}
    <li class={{ sounds: player.track?.id === t.id }}>
      {#if lead}<span class="num muted">{lead(t)}</span>{/if}
      <PlayCover trackId={t.has_artwork ? t.id : null} seed={t.artist} size={thumb} name={t.title ?? t.filename} on={player.track?.id === t.id && player.playing} onclick={() => play(t as unknown as Playing, { list })} />
      <div class="what">
        <div class="title"><a href={href('library', { track: t.id })}>{t.title ?? t.filename}</a></div>
        <div class="muted artist"><span class="by">{t.artist ?? 'Unknown artist'}</span>{#if t.mix}<span class="mix">· {t.mix}</span>{/if}</div>
      </div>
      <span class="muted note" title={note?.(t)}>{note?.(t) ?? ''}</span>
      <span class="num">{t.bpm ? f.bpm(t.bpm) : ''}</span>
      <span>{#if t.key_camelot}<KeyChip code={t.key_camelot} />{/if}</span>
      <span class="energy">{#if t.energy != null}<EnergyMeter value={t.energy} />{/if}</span>
      <span class="num muted">{f.duration(t.duration_s)}</span>
    </li>
  {/each}
</ol>

<style>
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
    container-type: inline-size;
  }
  li {
    display: grid;
    grid-template-columns: var(--thumb) minmax(0, 1fr) minmax(0, 10rem) 52px 48px 48px 48px;
    gap: var(--s-5);
    align-items: center;
    height: var(--row);
    content-visibility: auto;
    contain-intrinsic-height: var(--row);
    border-bottom: 1px solid var(--border);
  }
  .led li {
    grid-template-columns: 32px var(--thumb) minmax(0, 1fr) minmax(0, 10rem) 52px 48px 48px 48px;
  }
  li:hover {
    background: var(--surface-2);
  }
  .what > div,
  .by,
  .mix,
  .note {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .title {
    font-weight: 600;
  }
  .title a {
    color: inherit;
    text-decoration: none;
  }
  .title a:hover {
    text-decoration: underline;
  }
  /* Which version it is stays readable; a long list of artists gives way. */
  .artist {
    display: flex;
    gap: var(--s-2);
  }
  .mix {
    flex: none;
    max-width: 70%;
  }
  .sounds .title a {
    color: var(--accent);
  }
  .artist,
  .note {
    font-size: var(--t-2);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  :global([data-density='compact']) .what {
    display: flex;
    gap: var(--s-4);
    align-items: baseline;
  }
  @container (max-width: 620px) {
    li {
      grid-template-columns: var(--thumb) minmax(0, 1fr) 52px 48px 48px;
    }
    .led li {
      grid-template-columns: 32px var(--thumb) minmax(0, 1fr) 52px 48px 48px;
    }
    .note,
    .energy {
      display: none;
    }
  }
</style>
