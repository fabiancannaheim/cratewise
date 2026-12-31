<script lang="ts">
  // All songs of a question as covers: take out what doesn't belong, then answer once.
  // Only the covers on the screen exist in the page.
  import { ArrowLeft, Check, X } from '@lucide/svelte'
  import { currentTime, play, player, seek } from '../../lib/player.svelte'
  import { because, follow, listen, playing, review, songName, songs, title, type Question } from '../../lib/review.svelte'
  import { ui } from '../../lib/ui.svelte'
  import Artwork from '../Artwork.svelte'
  import PlayIcon from '../PlayIcon.svelte'
  import SongFacts from '../SongFacts.svelte'
  import Waveform from '../Waveform.svelte'

  let { q, field, at = $bindable(), out, heading = $bindable(), onflip, onall, onyes, onclose }: {
    q: Question
    field: string | null
    at: number
    out: Set<number>
    heading?: HTMLElement
    onflip: (id: number) => void
    onall: () => void
    onyes: () => void
    onclose: () => void
  } = $props()

  const GAP = 16
  let box = $state<HTMLElement>()
  let wide = $state(1000)
  let tall = $state(500)
  let top = $state(0)

  const least = $derived({ comfortable: 148, cozy: 122, compact: 96 }[ui.density])
  const text = $derived({ comfortable: 62, cozy: 56, compact: 50 }[ui.density])
  const per = $derived(Math.max(1, Math.floor((wide + GAP) / (least + GAP))))
  const size = $derived(Math.floor((wide + GAP) / per) - GAP)
  const row = $derived(size + text)
  const first = $derived(Math.max(0, Math.floor(top / row) - 1) * per)
  const seen = $derived(q.ids.slice(first, first + (Math.ceil(tall / row) + 3) * per))
  const song = $derived(review.song(q, q.ids[at]))
  const kept = $derived(q.ids.length - out.size)

  $effect(() => {
    void review.need(q, seen, field)
  })

  function go(i: number) {
    at = Math.max(0, Math.min(q.ids.length - 1, i))
    const y = Math.floor(at / per) * row
    if (box) {
      if (y < box.scrollTop) box.scrollTop = y
      else if (y + row > box.scrollTop + tall) box.scrollTop = y + row - tall
    }
    follow(review.song(q, q.ids[at]))
  }

  export function key(k: string): boolean {
    if (k === 'arrowright') go(at + 1)
    else if (k === 'arrowleft') go(at - 1)
    else if (k === 'arrowdown') go(at + per)
    else if (k === 'arrowup') go(at - per)
    else if (k === 'x') onflip(q.ids[at])
    else if (k === ' ') song && listen(song)
    else return false
    return true
  }
</script>

<header>
  <button class="big icon" onclick={onclose} aria-label="Back to the question" title="Back (Esc)"><ArrowLeft size={20} /></button>
  <div class="words">
    <h1 tabindex="-1" bind:this={heading}>{q.kind === 'genre' ? `What isn’t ${q.name}?` : 'Which ones don’t fit?'}</h1>
    <p>Take out what doesn’t belong, then answer for the rest. {because(q, null)}.</p>
  </div>
  <button class="ghost big" onclick={onall}>{out.size === q.ids.length ? 'Put all back' : 'Take all out'}</button>
  <button class="primary big" onclick={onyes}><Check size={20} /> {kept ? `Yes to ${kept.toLocaleString()}` : `No to all ${out.size.toLocaleString()}`}{out.size && kept ? `, no to ${out.size.toLocaleString()}` : ''} <kbd>Enter</kbd></button>
</header>

<div class="wall" role="group" aria-label="{title(q)}: {songs(q.ids.length)}" bind:this={box} bind:clientWidth={wide} bind:clientHeight={tall} onscroll={() => (top = box!.scrollTop)}>
  <div style:height="{Math.ceil(q.ids.length / per) * row}px"></div>
  {#each seen as id, k (id)}
    {@const i = first + k}
    {@const s = review.song(q, id)}
    {@const gone = out.has(id)}
    <div class={['one', { gone, at: i === at }]} style:width="{size}px" style:left="{(i % per) * (size + GAP)}px" style:top="{Math.floor(i / per) * row}px">
      <button class="cover" disabled={!s} tabindex={i === at ? 0 : -1} aria-label="Listen to {s ? songName(s) : 'this song'}" onclick={() => ((at = i), s && listen(s))}>
        <Artwork trackId={id} size={size - 8} seed={s?.artist} radius="var(--radius)" /><span class={['play', { now: playing(s) }]}><PlayIcon playing={playing(s)} size={24} /></span>
      </button>
      <button class="icon take" tabindex={i === at ? 0 : -1} aria-pressed={gone} aria-label="{gone ? 'Put back' : 'Take out'}: {s ? songName(s) : ''}" title={gone ? 'Put back' : 'Take out'} onclick={() => ((at = i), onflip(id))}><X size={18} /></button>
      <strong class="clip">{s ? songName(s) : ' '}</strong>
      <span class="clip">{s?.values ? s.values.map((v) => v.value).join(', ') : (s?.artist ?? ' ')}</span>
    </div>
  {/each}
</div>

<div class="deck">
  {#if song}
    <Artwork trackId={song.id} size={64} seed={song.artist} />
    <div class="who"><strong class="clip">{songName(song)}</strong><span class="clip muted">{because(q, song)}</span></div>
    <div class="sound">
      <Waveform trackId={song.id} duration={song.duration_s ?? 0} position={player.track?.id === song.id ? player.time : null} getPosition={currentTime} animate={playing(song)} height={52}
        onseek={(t) => (player.track?.id === song.id ? seek(t) : play(song, { startAt: t, list: () => undefined }))} />
    </div>
    <SongFacts {song} />
    <button onclick={() => listen(song)}><PlayIcon playing={playing(song)} size={15} /> {playing(song) ? 'Pause' : 'Play'} <kbd>Space</kbd></button>
    <button onclick={() => onflip(song.id)}>{out.has(song.id) ? 'Put back' : 'Take out'} <kbd>X</kbd></button>
  {/if}
</div>

<style>
  header {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-5) 0;
  }
  .words {
    flex: 1;
    min-width: 0;
    padding-left: var(--s-4);
  }
  h1 {
    margin: 0;
    font-size: var(--t-5);
  }
  h1:focus-visible {
    outline: none;
  }
  p {
    margin: var(--s-2) 0 0;
    color: var(--muted);
  }
  .wall {
    flex: 1;
    min-height: 0;
    position: relative;
    overflow: hidden auto;
    scrollbar-gutter: stable;
  }
  .one {
    position: absolute;
    display: grid;
  }
  .cover {
    position: relative;
    margin: var(--s-2);
    padding: 0;
    background: none;
  }
  .cover:disabled {
    opacity: 1;
  }
  .at .cover {
    box-shadow: 0 0 0 3px var(--accent);
  }
  .play {
    position: absolute;
    inset: auto auto 8px 8px;
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
    transition: opacity var(--fast) var(--ease);
  }
  .one:hover .play,
  .play.now {
    opacity: 0.9;
  }
  .take,
  .take:hover:not(:disabled) {
    position: absolute;
    top: 9px;
    right: 9px;
    border-radius: 50%;
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0;
  }
  .one:hover .take,
  .at .take,
  .gone .take,
  .take:focus-visible {
    opacity: 1;
  }
  .gone .cover {
    opacity: 0.25;
  }
  .gone .take {
    background: var(--bad-fill);
    color: var(--on-status);
  }
  .one strong,
  .one > span {
    padding: 0 var(--s-2);
    font-size: var(--t-2);
  }
  .one strong {
    font-weight: 600;
  }
  .one > span {
    color: var(--muted);
  }
  .gone strong {
    color: var(--faint);
    text-decoration: line-through;
  }
  .deck {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--s-5);
    min-height: 92px;
    border-top: 1px solid var(--border);
  }
  .who {
    display: grid;
    width: 240px;
  }
  .who .muted {
    font-size: var(--t-2);
  }
  .sound {
    flex: 1;
    min-width: 100px;
  }
  @media (max-width: 1360px) {
    .deck > :global(.facts) {
      display: none;
    }
  }
</style>
