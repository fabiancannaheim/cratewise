<script lang="ts">
  // Songs with a moment like the marked one (S5, D-095): the same kind of break, drop or groove
  // elsewhere in the library, each to be heard from that place.
  import { AudioWaveform, ListPlus, SlidersHorizontal } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type Job, type Track } from '../../lib/api'
  import { PARTS, type PartKind } from '../../lib/cues.svelte'
  import { bpm, count, duration as fmt } from '../../lib/format'
  import { whenJobDone } from '../../lib/jobs.svelte'
  import { play, player } from '../../lib/player.svelte'
  import { href } from '../../lib/router.svelte'
  import { toast } from '../../lib/toast.svelte'
  import AddToPlaylist from '../AddToPlaylist.svelte'
  import Artwork from '../Artwork.svelte'
  import Dialog from '../Dialog.svelte'
  import KeyChip from '../KeyChip.svelte'
  import Loading from '../Loading.svelte'
  import PlayIcon from '../PlayIcon.svelte'

  export type Stretch = { id: string; name: string; start_ms: number; end_ms: number }
  type Found = Track & { at_ms: number; part: PartKind | null }

  let { trackId, choices, onhear, onclose }: { trackId: number; choices: Stretch[]; onhear: (ms: number) => void; onclose: () => void } = $props()

  let picked = $state(0)
  const mine = $derived(choices[picked])
  let tempo = $state(false)
  let key = $state(false)
  let items = $state.raw<Found[] | null>(null)
  let read = $state(true)
  let error = $state<string | null>(null)
  let known = $state<{ songs: number; done: number; models: boolean } | null>(null)
  let reading = $state(false)
  let adding = $state<number | null>(null)

  let ticket = 0
  async function look() {
    const mineNow = ++ticket
    error = null
    try {
      const got = await api.get<{ read: boolean; items: Found[] }>(`/api/tracks/${trackId}/moments`, { start_ms: mine.start_ms, end_ms: mine.end_ms, tempo, key })
      if (mineNow !== ticket) return
      items = got.items
      read = got.read
    } catch (e) {
      if (mineNow === ticket) error = errorText(e)
    }
  }
  $effect(() => {
    void [mine, tempo, key]
    items = null
    void look()
  })

  async function count_() {
    known = await api.get<typeof known>('/api/tracks/moments').catch(() => null)
  }
  let off = () => {}
  onMount(() => {
    void count_()
    return () => off()
  })
  const missing = $derived(known ? known.songs - known.done : 0)

  async function readSongs(only: number[] | null) {
    reading = true
    try {
      const job = await api.post<Job>('/api/jobs', { kind: 'analyze', params: { moments: true, ...(only && { track_ids: only }) } })
      if (!only) toast('Cratewise reads the songs in the background. You can go on working.', { tone: 'info' })
      off = whenJobDone(job.id, () => {
        reading = false
        void count_()
        void look()
      })
    } catch (e) {
      reading = false
      toast(errorText(e), { tone: 'error' })
    }
  }

  const name = (t: Found) => t.title ?? t.filename
  const place = (t: Found) => `${t.part ? `${PARTS[t.part].name} at ` : 'At '}${fmt(t.at_ms / 1000)}`
  const on = (id: number) => player.track?.id === id && player.playing
</script>

<Dialog title="Similar moments" width="52rem" {onclose}>
  <div class="top">
    <button class="icon" aria-label={on(trackId) ? 'Pause' : 'Listen to my moment'} title="Listen to my moment" onclick={() => onhear(mine.start_ms)}><PlayIcon playing={on(trackId)} size={18} /></button>
    <div class="seg" role="group" aria-label="What to look for">
      {#each choices as c, i (c.id)}<button aria-pressed={picked === i} onclick={() => (picked = i)}>{c.name} <span class="num">{fmt(c.start_ms / 1000)}–{fmt(c.end_ms / 1000)}</span></button>{/each}
    </div>
    <span class="mix">
      <label><input type="checkbox" bind:checked={tempo} /> Tempo fits</label>
      <label><input type="checkbox" bind:checked={key} /> Key fits</label>
    </span>
  </div>

  <div class="found">
    {#if error}
      <Loading {error} onretry={look} />
    {:else if !items}
      <Loading rows={5} />
    {:else if !read}
      <div class="ask">
        {#if known && !known.models}
          <p>This needs the sound models: a free download, once. Everything stays on this computer.</p>
          <a class="button primary" href={href('settings', { to: 'sound' })}>Set up sound models</a>
        {:else if known && !known.done}
          <p>Your songs have to be read once more for this. It runs in the background and can take as long as the first analysis.</p>
          <button class="primary" disabled={reading} onclick={() => readSongs(null)}><AudioWaveform size={16} /> {reading ? 'Reading…' : 'Read my songs'}</button>
        {:else if known}
          <p>This song wasn’t read for it yet.</p>
          <button class="primary" disabled={reading} onclick={() => readSongs([trackId])}><AudioWaveform size={16} /> {reading ? 'Reading…' : 'Read this song'}</button>
        {/if}
      </div>
    {:else if !items.length}
      <p class="ask muted">{tempo || key ? 'Nothing that also fits like this. Take a tick away.' : 'No other song has been read for this yet.'}</p>
    {:else}
      <ul aria-label="Songs with a similar moment">
        {#each items as t (t.id)}
          <li class={{ on: player.track?.id === t.id }}>
            <button class="ghost icon" aria-label="{on(t.id) ? 'Pause' : 'Listen to'} {name(t)}, {place(t)}" onclick={() => play(t, { startAt: t.at_ms / 1000 })}><PlayIcon playing={on(t.id)} size={16} /></button>
            <Artwork trackId={t.id} size={36} seed={t.artist ?? t.filename} radius="var(--radius-sm)" />
            <span class="who"><b class="clip">{name(t)}{#if t.mix}{' '}<i>{t.mix}</i>{/if}</b><span class="clip muted">{t.artist ?? 'Unknown artist'}</span></span>
            <span class="num">{place(t)}</span>
            <span class="num bpm">{bpm(t.bpm)}</span>
            <span class="key"><KeyChip code={t.key_camelot} size="sm" /></span>
            <button class="ghost icon" aria-label="Add {name(t)} to a playlist" title="Add to a playlist" onclick={() => (adding = t.id)}><ListPlus size={17} /></button>
            <a class="button ghost icon" href={href('cues', { of: String(t.id) })} aria-label="Set cues in {name(t)}" title="Set cues in this song" onclick={onclose}><SlidersHorizontal size={16} /></a>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
  {#if read && items?.length}
    <p class="muted small">
      Closest first. Found by the sound alone, so take it as an idea and listen.
      {#if missing > 0 && known?.models}{' '}{count(known.done)} of {count(known.songs)} songs are read so far. <button class="link" disabled={reading} onclick={() => readSongs(null)}>{reading ? 'Reading…' : 'Read the rest'}</button>{/if}
    </p>
  {/if}
  {#snippet buttons()}<button onclick={onclose}>Close</button>{/snippet}
</Dialog>

{#if adding !== null}<AddToPlaylist ids={[adding]} onclose={() => (adding = null)} />{/if}

<style>
  .top,
  .mix,
  label,
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .top {
    flex-wrap: wrap;
    margin-bottom: var(--s-5);
  }
  .mix {
    gap: var(--s-6);
    margin-left: auto;
  }
  label {
    gap: var(--s-3);
    min-height: var(--control);
  }
  .found {
    height: 26rem;
    max-height: 55vh;
    overflow: auto;
  }
  .ask {
    display: grid;
    justify-items: center;
    align-content: center;
    gap: var(--s-5);
    height: 100%;
    max-width: 30rem;
    margin: 0 auto;
    text-align: center;
  }
  p {
    margin: 0;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    min-height: var(--row);
    padding: var(--s-1) var(--s-3);
    border-radius: var(--radius);
  }
  li:hover {
    background: var(--surface-2);
  }
  li.on {
    background: var(--accent-soft);
  }
  .who {
    display: grid;
    flex: 1;
    min-width: 0;
  }
  .who .muted,
  .small {
    font-size: var(--t-2);
  }
  .who i {
    font-style: normal;
    font-weight: 400;
    color: var(--muted);
  }
  .bpm {
    width: 3.5rem;
    text-align: right;
  }
  .key {
    width: 3rem;
  }
  .small {
    margin-top: var(--s-4);
  }
</style>
