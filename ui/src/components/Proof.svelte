<script lang="ts">
  // Proof of the sound quality (M19): a picture of the whole song, how sure the verdict
  // is, and a listen to only the sound above the cutoff. With several copies, the same
  // 20 seconds of each, so the difference is heard rather than read.
  import { Pause, Play } from '@lucide/svelte'
  import { onDestroy } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { player, toggle } from '../lib/player.svelte'

  type Copy = { id: number; name: string }
  type Numbers = {
    hz: number[]
    db: number[]
    cutoff_hz: number | null
    verdict: string | null
    confidence: number | null
    word: 'clear' | 'likely' | 'unsure' | null
    above_hz: number
    start_s: number
    seconds: number
  }

  let { copies }: { copies: Copy[] } = $props()

  const TOP_HZ = 22050
  const VERDICTS: Record<string, string> = {
    ok: 'As good as it claims',
    low_bitrate: 'The highs are cut off: small file',
    fake_lossless: 'Made from an MP3',
    suspicious: 'Maybe made from an MP3',
  }
  const WORDS = { clear: 'Clear', likely: 'Likely', unsure: 'Unsure, have a listen' }

  let found = $state<Record<number, Numbers>>({})
  let failed = $state<Record<number, string>>({})
  let playing = $state<{ id: number; above: boolean } | null>(null)
  let sound = $state('')

  const wanted = $derived(copies.map((c) => c.id).join(','))
  const ready = $derived(copies.filter((c) => found[c.id]))
  // The same filter and the same seconds for every copy, or it wouldn't be a fair comparison.
  const above = $derived(ready.length ? Math.min(...ready.map((c) => found[c.id].above_hz)) : 16000)
  // … and a moment that even the shortest copy has.
  const start = $derived(
    ready.length ? Math.max(0, Math.min(found[ready[0].id].start_s, ...ready.map((c) => Math.floor(found[c.id].seconds) - 20))) : 0,
  )
  const khz = (hz: number) => (hz / 1000).toFixed(hz % 1000 ? 1 : 0)

  $effect(() => {
    const ids = wanted.split(',').map(Number)
    let stale = false
    stop()
    found = {}
    failed = {}
    void (async () => {
      for (const id of ids) {
        if (stale) return
        try {
          const n = await api.get<Numbers>(`/api/tracks/${id}/proof`)
          if (!stale) found[id] = n
        } catch (e) {
          if (!stale) failed[id] = errorText(e)
        }
      }
    })()
    return () => (stale = true)
  })

  const audio = new Audio()
  audio.loop = true
  audio.addEventListener('error', () => {
    if (playing) sound = 'This part can’t be played.'
    playing = null
  })
  onDestroy(stop)

  // The normal player and the proof never sound at the same time.
  $effect(() => {
    if (player.playing && playing) stop()
  })

  function stop() {
    audio.pause()
    playing = null
  }

  function listen(id: number, high: boolean) {
    if (playing?.id === id && playing.above === high) return stop()
    if (player.playing) toggle()
    const at = playing ? audio.currentTime : 0 // go on from the same moment: A/B
    sound = ''
    playing = { id, above: high }
    audio.volume = player.volume
    audio.src = `/api/tracks/${id}/proof.wav?start=${start}${high ? `&above=${above}` : ''}`
    audio.onloadedmetadata = () => (audio.currentTime = at % (audio.duration || 20))
    audio.play().catch(() => {})
  }
</script>

<div class="proof">
  {#if ready.length}
    <p class="muted small">
      Bright means loud, from the start (left) to the end (right). Real lossless sound reaches the top with every hi-hat.
      A file made from an MP3 stops at a flat ceiling.
    </p>
  {/if}
  {#each copies as c (c.id)}
    {@const n = found[c.id]}
    <section aria-label={c.name}>
      {#if copies.length > 1}<h3 class="clip" title={c.name}>{c.name}</h3>{/if}
      {#if failed[c.id]}
        <p class="error">{failed[c.id]}</p>
      {:else if !n}
        <p class="muted" role="status">Looking at the whole song…</p>
      {:else}
        <figure>
          <img src="/api/tracks/{c.id}/spectrogram.png" alt="Sound picture of {c.name}: time from left to right, 0 to 22 kHz from bottom to top" />
          {#each [5000, 10000, 15000, 20000] as hz (hz)}
            <span class="tick num" style:bottom="{(100 * hz) / TOP_HZ}%">{hz / 1000}k</span>
          {/each}
          {#if n.cutoff_hz}
            <i style:bottom="{(100 * n.cutoff_hz) / TOP_HZ}%"></i>
          {/if}
        </figure>
        <p class="says">
          <strong>{VERDICTS[n.verdict ?? ''] ?? 'Too quiet up high to tell'}</strong>
          {#if n.cutoff_hz}<span class="muted num">{n.verdict === 'ok' ? 'sound up to' : 'stops at'} {(n.cutoff_hz / 1000).toFixed(1)} kHz</span>{/if}
          {#if n.word}<span class={['sure', n.word]} title="How much the sound itself backs this: {n.confidence} %">{WORDS[n.word]}</span>{/if}
        </p>
        <div class="listen" role="group" aria-label="Listen to 20 seconds of {c.name}">
          {#each [true, false] as high (high)}
            {@const on = playing?.id === c.id && playing.above === high}
            <button class={{ on }} aria-pressed={on} onclick={() => listen(c.id, high)}>
              {#if on}<Pause size={14} />{:else}<Play size={14} />{/if}
              {high ? `Only above ${khz(above)} kHz` : 'Everything'}
            </button>
          {/each}
        </div>
      {/if}
    </section>
  {/each}
  {#if sound}<p class="error" role="alert">{sound}</p>{/if}
  {#if ready.length}
    <p class="muted small">
      The loudest 20 seconds. “Only above” leaves out all the music below and makes the rest louder: a real file hisses
      and ticks along with the hi-hats, a fake stays almost silent.
    </p>
  {/if}
</div>

<style>
  .proof {
    display: grid;
    gap: var(--s-4);
  }
  section {
    display: grid;
    gap: var(--s-2);
    min-width: 0;
  }
  h3 {
    margin: 0;
    font-size: var(--t-1);
  }
  figure {
    position: relative;
    margin: 0;
    height: 132px;
    border-radius: var(--radius);
    overflow: hidden;
    background: var(--picture);
  }
  img {
    display: block;
    width: 100%;
    height: 100%;
  }
  .tick {
    position: absolute;
    left: 0;
    transform: translateY(50%);
    padding: 0 var(--s-1);
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--picture) 72%, transparent);
    color: var(--picture-text);
    font-size: var(--t-2);
    line-height: 1.2;
  }
  figure i {
    position: absolute;
    left: 0;
    right: 0;
    border-top: 2px dashed var(--picture-line);
  }
  .says {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--s-1) var(--s-2);
    margin: 0;
  }
  .sure {
    margin-left: auto;
    padding: 0 var(--s-2);
    border: 1px solid var(--border);
    border-radius: var(--r-full);
    font-size: var(--t-2);
  }
  .sure.unsure {
    border-style: dashed;
    color: var(--warn);
  }
  .listen {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .listen button {
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
  }
  .listen .on {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .small {
    font-size: var(--t-2);
    margin: 0;
  }
</style>
