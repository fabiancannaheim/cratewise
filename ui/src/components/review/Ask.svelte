<script lang="ts">
  // One question fills the page: the cover, the sound, what would change, and why.
  import { Check, ExternalLink, Replace, X } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import { duration } from '../../lib/format'
  import { currentTime, player, seek } from '../../lib/player.svelte'
  import { asks, because, listen, playing, songName, songs, type Detail, type Question, type Song } from '../../lib/review.svelte'
  import { play } from '../../lib/player.svelte'
  import { href } from '../../lib/router.svelte'
  import Artwork from '../Artwork.svelte'
  import PlayIcon from '../PlayIcon.svelte'
  import SongFacts from '../SongFacts.svelte'
  import Waveform from '../Waveform.svelte'
  import Change from './Change.svelte'

  let { q, id, ids, at, song, near, one, out, picks, back, heading = $bindable(), onpick, onsay, onchoose, onwall, onsingle, onat }: {
    q: Question
    id: number
    ids: number[]
    at: number
    song: Song | undefined
    /** The next covers of the pile. */
    near: number[]
    /** Answered song by song. */
    one: boolean
    /** Taken out of the group. */
    out: Set<number>
    picks: Set<number>
    back: boolean
    heading?: HTMLElement
    onpick: (d: Detail) => void
    onsay: (v: 'yes' | 'swap' | 'no' | 'later') => void
    onchoose: (mbid: string) => void
    onwall: () => void
    onsingle: () => void
    onat: (i: number) => void
  } = $props()

  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  let foot = $state(1168)
  // As many small covers as fit beside the undo message.
  const STRIP = $derived(Math.max(4, Math.min(14, Math.floor((foot - 700) / 52))))
  const group = $derived(ids.length > 1 && q.kind !== 'recording')
  const kept = $derived(ids.length - out.size)
  // The strip moves along with the song in front.
  const from = $derived(Math.max(0, Math.min(at - STRIP + 2, ids.length - STRIP)))
  const here = $derived(player.track?.id === id)
  const values = $derived(song?.values ?? [])
  const yes = $derived(
    one || !group
      ? q.kind === 'detail' && picks.size < new Set(values.map((v) => v.field)).size && picks.size
        ? `Yes to ${picks.size} of ${values.length}`
        : 'Yes'
      : out.size
        ? `Yes to ${kept}, no to ${out.size}`
        : `Yes, all ${ids.length.toLocaleString()}`,
  )
  const longer = (d: number | null) => (d == null || !song?.duration_s ? 0 : d - song.duration_s)
  const same = (a: string | null, b: string | null) => (a ?? '').trim().toLowerCase() === (b ?? '').trim().toLowerCase()
</script>

{#key `${q.key}${one ? id : ''}`}
  <div class="focus" in:fly={{ x: back ? -48 : 48, duration: calm ? 0 : 200 }}>
    <div class="art">
      {#if group && !one}{#each near as n, i (n)}<span class="pile p{near.length - i}"><Artwork trackId={n} size="fill" seed={String(n)} radius="var(--radius-lg)" /></span>{/each}{/if}
      <button class="front" aria-keyshortcuts="Space" disabled={!song} onclick={() => song && listen(song)} aria-label={playing(song) ? 'Pause' : `Listen to ${song ? songName(song) : 'this song'}`}>
        <Artwork trackId={id} size="fill" seed={song?.artist} radius="var(--radius-lg)" />
        <span class="disc"><PlayIcon playing={playing(song)} size={30} /></span>
      </button>
      <kbd aria-hidden="true">Space</kbd>
    </div>

    <div class="body">
      <div>
        <h1 tabindex="-1" bind:this={heading}>{asks(q, one || !group)}</h1>
        {#if song || group}<p class="why">{because(q, one || !group ? (song ?? null) : null)}.</p>{/if}
      </div>

      {#if song}
        <div class="song">
          <div>
            <a class="name" href={href('library', { track: id })} title="Open in the library: {song.filename}">{songName(song)}</a>
            <span class="artist clip">{song.artist ?? (song.title ? 'Unknown artist' : 'No artist yet')}</span>
          </div>
          <Waveform trackId={id} duration={song.duration_s ?? 0} position={here ? player.time : null} getPosition={currentTime} animate={here && player.playing} height={72}
            onseek={(s) => (here ? seek(s) : play(song, { startAt: s, list: () => undefined }))} />
          <div class="line">
            <SongFacts {song} genre={q.kind === 'genre' ? null : song.genre_names} />
            <span class="num muted">{here ? `${duration(player.time)} / ` : ''}{duration(song.duration_s)}</span>
          </div>
          {#if here && player.error}<p class="error">{player.error}</p>{/if}
        </div>

        {#if q.kind === 'recording'}
          {#if ids.length > 1}<p class="note">You have this song in {ids.length} files. The answer counts for all of them.</p>{/if}
          <div class="cands">
            {#each song.candidates ?? [] as c, i (c.mbid)}
              {@const more = longer(c.duration_s)}
              <div class="cand">
                <button onclick={() => onchoose(c.mbid)}>
                  <span class="top"><kbd>{i + 1}</kbd>{#if i === 0}<span class="best">Best match</span>{/if}<span class="num muted">{Math.round(c.score * 100)} %</span></span>
                  <strong class={{ dif: !same(c.title, songName(song)) && !same(c.title, song.title) }}>{c.title || 'Untitled'}</strong>
                  <span class={{ dif: !same(c.artist, song.artist) }}>{c.artist || 'Unknown artist'}</span>
                  <span class={['num', { dif: Math.abs(more) > 3 }]}>{duration(c.duration_s)}{Math.abs(more) > 3 ? `, ${Math.round(Math.abs(more))} s ${more > 0 ? 'longer' : 'shorter'} than your file` : ', like your file'}</span>
                </button>
                <a href="https://musicbrainz.org/recording/{c.mbid}" target="_blank" rel="noreferrer" aria-label="{c.title} on MusicBrainz">MusicBrainz <ExternalLink size={13} /></a>
              </div>
            {/each}
          </div>
        {:else if !q.other}
          <Change {q} {song} picks={one || !group ? picks : null} {onpick} />
        {/if}
      {:else}<div class="wait" aria-label="Loading"></div>{/if}

      <div class="acts">
        {#if q.other}
          {@const some = group && !one ? ` for ${kept}` : ''}
          <button class="big" onclick={() => onsay('no')}>Only {q.other} <kbd>N</kbd></button>
          <button class="big" onclick={() => onsay('swap')}><Replace size={20} /> {q.name} instead{some} <kbd>I</kbd></button>
          <button class="big" onclick={() => onsay('yes')}><Check size={20} /> Both{some} <kbd>Y</kbd></button>
        {:else if q.kind !== 'recording'}<button class="primary big" onclick={() => onsay('yes')}><Check size={20} /> {yes} <kbd>Y</kbd></button>{/if}
        {#if !q.other}<button class="big" onclick={() => onsay('no')}><X size={20} /> {q.kind === 'recording' ? 'None of these' : one || !group ? 'No' : 'No, none'} <kbd>N</kbd></button>{/if}
        {#if group && !one}<button class="big" onclick={onwall}>Take some out <kbd>T</kbd></button>{/if}
        <button class="big ghost" onclick={() => onsay('later')}>Later <kbd>S</kbd></button>
      </div>
    </div>
  </div>
{/key}

<div class="foot" bind:clientWidth={foot}>
  {#if group}
    <span class="hint">{one ? `${songs(ids.length)} left in this group` : 'Listen to a few'} <kbd>←</kbd> <kbd>→</kbd></span>
    {#each ids.slice(from, from + STRIP) as n, i (n)}
      <button class={['mini', { on: from + i === at, gone: out.has(n) }]} aria-label="Song {from + i + 1} of {ids.length}" aria-current={from + i === at ? 'true' : undefined} onclick={() => onat(from + i)}><Artwork trackId={n} size={44} seed={String(n)} radius="var(--radius-sm)" /></button>
    {/each}
    {#if q.how !== 'check'}<button class="ghost" aria-pressed={one} onclick={onsingle}>{one ? 'All at once' : 'One by one'} <kbd>O</kbd></button>{/if}
  {/if}
</div>

<style>
  .focus {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: min(38%, 52vh) minmax(0, 1fr);
    gap: clamp(var(--s-8), 4.5vw, calc(var(--s-8) * 2));
    align-items: center;
  }
  .art {
    position: relative;
  }
  .front {
    position: relative;
    display: block;
    width: 100%;
    padding: 0;
    background: none;
    border-radius: var(--radius-lg);
  }
  .front:disabled {
    opacity: 1;
  }
  .disc,
  .art > kbd {
    position: absolute;
    left: 50%;
    transform: translate(-50%, 0);
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0.86;
  }
  .disc {
    top: calc(50% - 38px);
    width: 76px;
    height: 76px;
    display: grid;
    place-items: center;
    border-radius: 50%;
  }
  .front:hover .disc {
    opacity: 1;
  }
  .art > kbd {
    bottom: var(--s-5);
    pointer-events: none;
  }
  .pile {
    position: absolute;
    inset: 0;
  }
  .p1 {
    transform: translate(14px, -12px) scale(0.985);
    filter: brightness(0.62);
  }
  .p2 {
    transform: translate(28px, -24px) scale(0.97);
    filter: brightness(0.4);
  }
  .body {
    display: grid;
    gap: clamp(var(--s-5), 2.4vh, var(--s-7));
    min-width: 0;
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
    text-wrap: balance;
  }
  h1:focus-visible {
    outline: none;
  }
  p {
    margin: 0;
  }
  .why {
    margin-top: var(--s-4);
    color: var(--muted);
  }
  .note {
    color: var(--muted);
  }
  .song {
    display: grid;
    gap: var(--s-4);
    min-width: 0;
  }
  .name {
    display: -webkit-box;
    overflow: hidden;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    font-size: var(--t-4);
    font-weight: 600;
    text-decoration: none;
    overflow-wrap: anywhere;
  }
  .name:hover {
    text-decoration: underline;
  }
  .artist {
    display: block;
    color: var(--muted);
  }
  .line {
    display: flex;
    justify-content: space-between;
    gap: var(--s-5);
  }
  .acts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
  }
  .acts button {
    padding: 0 var(--s-6);
  }
  .cands {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: var(--s-4);
    max-height: 34vh;
    overflow: auto;
  }
  .cand {
    display: flex;
    flex-direction: column;
    background: var(--surface-2);
    border-radius: var(--radius-lg);
    font-size: var(--t-2);
  }
  .cand button {
    flex: 1;
    display: grid;
    justify-content: stretch;
    align-content: start;
    gap: var(--s-2);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    background: none;
    color: var(--muted);
    text-align: left;
    white-space: normal;
    font-weight: 400;
  }
  .cand button:hover {
    background: var(--surface-3);
  }
  .cand strong {
    font-size: var(--t-3);
    font-weight: 600;
    color: var(--text);
    overflow-wrap: anywhere;
  }
  .cand a {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    min-height: var(--control);
    padding: 0 var(--s-5);
    color: var(--muted);
  }
  .top {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-2);
  }
  .top .num {
    margin-left: auto;
  }
  .best {
    font-weight: 600;
    color: var(--ok);
  }
  .cand .dif {
    color: var(--warn);
  }
  .wait {
    height: 200px;
  }
  .foot {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: 60px;
  }
  .foot::after {
    content: "";
    flex: 1 0 400px; /* the undo message lies there */
  }
  .hint {
    margin-right: var(--s-4);
    font-size: var(--t-2);
    color: var(--muted);
    white-space: nowrap;
  }
  .mini {
    width: 48px;
    height: 48px;
    padding: var(--s-1);
    background: none;
    border-radius: var(--radius);
  }
  .mini.on {
    box-shadow: 0 0 0 2px var(--accent);
  }
  .mini.gone {
    opacity: 0.3;
  }
</style>
